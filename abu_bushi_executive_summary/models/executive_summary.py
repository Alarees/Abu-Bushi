# -*- coding: utf-8 -*-
import logging
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

POS_DONE_STATES = ['paid', 'done', 'invoiced']
EXPENSE_ACCOUNT_TYPES = ['expense', 'expense_depreciation', 'expense_direct_cost']


class AbuExecutiveSummary(models.AbstractModel):
    _name = 'abu.executive.summary'
    _description = 'Executive Summary Data Provider'

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _card(label, value, prev=None, type_='number', good=None):
        """good: 'up' (increase is good), 'down' (increase is bad) or None."""
        return {'label': label, 'value': value, 'prev': prev, 'type': type_, 'good': good}

    @staticmethod
    def _col(key, label, type_='number'):
        return {'key': key, 'label': label, 'type': type_}

    def _dt_range(self, d_from, d_to):
        """Local dates (user timezone) -> naive UTC datetimes."""
        tz = pytz.timezone(self.env.user.tz or 'UTC')

        def conv(d, t):
            return tz.localize(datetime.combine(d, t)).astimezone(pytz.utc).replace(tzinfo=None)

        return conv(d_from, time.min), conv(d_to, time.max)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    @api.model
    def get_data(self, date_from, date_to):
        if not self.env.user.has_group('abu_bushi_executive_summary.group_executive_summary'):
            raise AccessError("ليست لديك صلاحية عرض الملخص التنفيذي.")
        cids = self.env.companies.ids
        self = self.sudo()

        d_from = fields.Date.to_date(date_from)
        d_to = fields.Date.to_date(date_to)
        if d_from > d_to:
            d_from, d_to = d_to, d_from
        days = (d_to - d_from).days + 1
        p_to = d_from - timedelta(days=1)
        p_from = p_to - timedelta(days=days - 1)

        cur = {'d': (d_from, d_to), 'dt': self._dt_range(d_from, d_to)}
        prv = {'d': (p_from, p_to), 'dt': self._dt_range(p_from, p_to)}

        sections = []
        for key, title, icon, builder in (
            ('sales', 'المبيعات (نقاط البيع)', 'fa-shopping-cart', self._section_sales),
            ('purchases', 'المشتريات', 'fa-truck', self._section_purchases),
            ('expenses', 'المنصرفات', 'fa-money', self._section_expenses),
            ('stock', 'المخزون', 'fa-cubes', self._section_stock),
        ):
            section = {'key': key, 'title': title, 'icon': icon, 'cards': [], 'tables': [], 'error': False}
            try:
                section['cards'], section['tables'] = builder(cids, cur, prv, days)
            except Exception:  # keep the other sections alive
                _logger.exception("Executive summary: section %s failed", key)
                section['error'] = True
            sections.append(section)

        return {
            'date_from': fields.Date.to_string(d_from),
            'date_to': fields.Date.to_string(d_to),
            'prev_from': fields.Date.to_string(p_from),
            'prev_to': fields.Date.to_string(p_to),
            'days': days,
            'currency': self.env.company.currency_id.symbol or '',
            'sections': sections,
        }

    # ------------------------------------------------------------------
    # Sales (POS)
    # ------------------------------------------------------------------
    def _pos_domain(self, cids, rng):
        start, end = rng['dt']
        return [('state', 'in', POS_DONE_STATES), ('company_id', 'in', cids),
                ('date_order', '>=', start), ('date_order', '<=', end)]

    def _section_sales(self, cids, cur, prv, days):
        Order = self.env['pos.order']
        Line = self.env['pos.order.line']
        totals = {}
        for name, rng in (('cur', cur), ('prv', prv)):
            res = Order._read_group(self._pos_domain(cids, rng), aggregates=['amount_total:sum', '__count'])
            total, count = res[0] if res else (0.0, 0)
            totals[name] = (total or 0.0, count or 0)
        (t, c), (pt, pc) = totals['cur'], totals['prv']
        cards = [
            self._card('إجمالي المبيعات', t, pt, 'money', 'up'),
            self._card('عدد الطلبات', c, pc, 'number', 'up'),
            self._card('متوسط قيمة الطلب', t / c if c else 0.0, pt / pc if pc else 0.0, 'money', 'up'),
        ]

        dom = self._pos_domain(cids, cur)
        line_dom = [('order_id.state', 'in', POS_DONE_STATES), ('order_id.company_id', 'in', cids),
                    ('order_id.date_order', '>=', cur['dt'][0]), ('order_id.date_order', '<=', cur['dt'][1])]
        products = [{'name': p.display_name, 'qty': q or 0.0, 'amount': a or 0.0}
                    for p, q, a in Line._read_group(line_dom, ['product_id'],
                                                    ['qty:sum', 'price_subtotal_incl:sum'],
                                                    order='price_subtotal_incl:sum desc', limit=10)]
        customers = [{'name': p.display_name if p else 'عميل نقدي / بدون عميل', 'count': n, 'amount': a or 0.0}
                     for p, a, n in Order._read_group(dom, ['partner_id'], ['amount_total:sum', '__count'],
                                                      order='amount_total:sum desc', limit=10)]
        branches = [{'name': cfg.display_name, 'count': n, 'amount': a or 0.0}
                    for cfg, a, n in Order._read_group(dom, ['config_id'], ['amount_total:sum', '__count'],
                                                       order='amount_total:sum desc')]
        tables = [
            {'title': 'المبيعات حسب نقطة البيع', 'columns': [
                self._col('name', 'نقطة البيع', 'text'), self._col('count', 'الطلبات'),
                self._col('amount', 'الإجمالي', 'money')], 'rows': branches},
            {'title': 'أعلى 10 منتجات', 'columns': [
                self._col('name', 'المنتج', 'text'), self._col('qty', 'الكمية'),
                self._col('amount', 'الإجمالي', 'money')], 'rows': products},
            {'title': 'أعلى 10 عملاء', 'columns': [
                self._col('name', 'العميل', 'text'), self._col('count', 'الطلبات'),
                self._col('amount', 'الإجمالي', 'money')], 'rows': customers},
        ]
        return cards, tables

    # ------------------------------------------------------------------
    # Purchases (confirmed purchase orders)
    # ------------------------------------------------------------------
    def _po_domain(self, cids, rng):
        start, end = rng['dt']
        return [('state', 'in', ['purchase', 'done']), ('company_id', 'in', cids),
                ('date_order', '>=', start), ('date_order', '<=', end)]

    def _section_purchases(self, cids, cur, prv, days):
        PO = self.env['purchase.order']
        POL = self.env['purchase.order.line']
        totals = {}
        for name, rng in (('cur', cur), ('prv', prv)):
            res = PO._read_group(self._po_domain(cids, rng), aggregates=['amount_total:sum', '__count'])
            total, count = res[0] if res else (0.0, 0)
            totals[name] = (total or 0.0, count or 0)
        (t, c), (pt, pc) = totals['cur'], totals['prv']
        cards = [
            self._card('إجمالي المشتريات', t, pt, 'money', None),
            self._card('عدد أوامر الشراء', c, pc, 'number', None),
            self._card('متوسط قيمة الأمر', t / c if c else 0.0, pt / pc if pc else 0.0, 'money', None),
        ]
        dom = self._po_domain(cids, cur)
        vendors = [{'name': p.display_name, 'count': n, 'amount': a or 0.0}
                   for p, a, n in PO._read_group(dom, ['partner_id'], ['amount_total:sum', '__count'],
                                                 order='amount_total:sum desc', limit=10)]
        line_dom = [('order_id.state', 'in', ['purchase', 'done']), ('order_id.company_id', 'in', cids),
                    ('order_id.date_order', '>=', cur['dt'][0]), ('order_id.date_order', '<=', cur['dt'][1]),
                    ('display_type', '=', False)]
        products = [{'name': p.display_name, 'qty': q or 0.0, 'amount': a or 0.0}
                    for p, q, a in POL._read_group(line_dom, ['product_id'], ['product_qty:sum', 'price_total:sum'],
                                                   order='price_total:sum desc', limit=10)]
        tables = [
            {'title': 'أعلى 10 موردين', 'columns': [
                self._col('name', 'المورد', 'text'), self._col('count', 'الأوامر'),
                self._col('amount', 'الإجمالي', 'money')], 'rows': vendors},
            {'title': 'أعلى 10 منتجات مشتراة', 'columns': [
                self._col('name', 'المنتج', 'text'), self._col('qty', 'الكمية'),
                self._col('amount', 'الإجمالي', 'money')], 'rows': products},
        ]
        return cards, tables

    # ------------------------------------------------------------------
    # Expenses (expense accounts in journal entries + hr.expense)
    # ------------------------------------------------------------------
    def _aml_domain(self, cids, rng):
        d_from, d_to = rng['d']
        return [('parent_state', '=', 'posted'), ('company_id', 'in', cids),
                ('account_id.account_type', 'in', EXPENSE_ACCOUNT_TYPES),
                ('date', '>=', d_from), ('date', '<=', d_to)]

    def _section_expenses(self, cids, cur, prv, days):
        AML = self.env['account.move.line']
        totals = {}
        for name, rng in (('cur', cur), ('prv', prv)):
            res = AML._read_group(self._aml_domain(cids, rng), aggregates=['balance:sum'])
            totals[name] = (res[0][0] if res else 0.0) or 0.0
        cards = [self._card('المصروفات في القيود المحاسبية', totals['cur'], totals['prv'], 'money', 'down')]

        accounts = [{'name': acc.display_name, 'amount': a or 0.0}
                    for acc, a in AML._read_group(self._aml_domain(cids, cur), ['account_id'], ['balance:sum'],
                                                  order='balance:sum desc', limit=15)]
        tables = [{'title': 'المصروفات حسب الحساب (القيود المرحّلة)', 'columns': [
            self._col('name', 'الحساب', 'text'), self._col('amount', 'المبلغ', 'money')], 'rows': accounts}]

        # hr.expense -- kept separate: expenses already posted (state done) are
        # also inside the journal entries above, approved-but-unposted are not.
        if 'hr.expense' in self.env:
            try:
                Exp = self.env['hr.expense']
                amount_field = 'total_amount_company' if 'total_amount_company' in Exp._fields else 'total_amount'
                agg = '%s:sum' % amount_field

                def exp_dom(rng, states):
                    d_from, d_to = rng['d']
                    return [('state', 'in', states), ('company_id', 'in', cids),
                            ('date', '>=', d_from), ('date', '<=', d_to)]

                approved = {}
                posted = {}
                for name, rng in (('cur', cur), ('prv', prv)):
                    r1 = Exp._read_group(exp_dom(rng, ['approved']), aggregates=[agg])
                    r2 = Exp._read_group(exp_dom(rng, ['done']), aggregates=[agg])
                    approved[name] = (r1[0][0] if r1 else 0.0) or 0.0
                    posted[name] = (r2[0][0] if r2 else 0.0) or 0.0
                cards += [
                    self._card('مصروفات الموظفين المعتمدة (غير مرحّلة)', approved['cur'], approved['prv'], 'money', 'down'),
                    self._card('مصروفات الموظفين المرحّلة (ضمن القيود)', posted['cur'], posted['prv'], 'money', 'down'),
                ]
                by_emp = [{'name': emp.display_name if emp else '-', 'amount': a or 0.0}
                          for emp, a in Exp._read_group(exp_dom(cur, ['approved', 'done']), ['employee_id'], [agg],
                                                        order='%s desc' % agg, limit=10)]
                by_cat = [{'name': prod.display_name if prod else '-', 'amount': a or 0.0}
                          for prod, a in Exp._read_group(exp_dom(cur, ['approved', 'done']), ['product_id'], [agg],
                                                         order='%s desc' % agg, limit=10)]
                tables += [
                    {'title': 'مصروفات الموظفين حسب الموظف', 'columns': [
                        self._col('name', 'الموظف', 'text'), self._col('amount', 'المبلغ', 'money')], 'rows': by_emp},
                    {'title': 'مصروفات الموظفين حسب النوع', 'columns': [
                        self._col('name', 'نوع المصروف', 'text'), self._col('amount', 'المبلغ', 'money')], 'rows': by_cat},
                ]
            except Exception:
                _logger.exception("Executive summary: hr.expense block failed")
        return cards, tables

    # ------------------------------------------------------------------
    # Stock (quantities + turnover, no monetary values)
    # ------------------------------------------------------------------
    def _out_moves(self, cids, rng, groupby):
        start, end = rng['dt']
        dom = [('state', '=', 'done'), ('company_id', 'in', cids),
               ('date', '>=', start), ('date', '<=', end),
               ('location_id.usage', '=', 'internal'),
               ('location_dest_id.usage', 'in', ['customer', 'production'])]
        return self.env['stock.move.line']._read_group(dom, [groupby], ['quantity:sum'])

    def _section_stock(self, cids, cur, prv, days):
        Quant = self.env['stock.quant']
        quants_dom = [('location_id.usage', '=', 'internal'), ('company_id', 'in', cids)]

        onhand = defaultdict(float)
        wh_onhand = defaultdict(float)
        wh_names = {}
        for prod, q in Quant._read_group(quants_dom, ['product_id'], ['quantity:sum']):
            onhand[prod.id] += q or 0.0
        for loc, q in Quant._read_group(quants_dom, ['location_id'], ['quantity:sum']):
            wh = loc.warehouse_id
            wh_onhand[wh.id] += q or 0.0
            wh_names[wh.id] = wh.display_name if wh else 'بدون مستودع'

        out = defaultdict(float)
        for prod, q in self._out_moves(cids, cur, 'product_id'):
            out[prod.id] += q or 0.0
        wh_out = defaultdict(float)
        for loc, q in self._out_moves(cids, cur, 'location_id'):
            wh_out[loc.warehouse_id.id] += q or 0.0
        prev_out_total = sum(q or 0.0 for _p, q in self._out_moves(cids, prv, 'product_id'))

        total_onhand = sum(onhand.values())
        total_out = sum(out.values())
        turnover = total_out / total_onhand if total_onhand > 0 else 0.0
        prev_turnover = prev_out_total / total_onhand if total_onhand > 0 else 0.0
        cover_days = days * total_onhand / total_out if total_out > 0 else None

        prod_ids = set(onhand) | set(out)
        names = {p.id: p.display_name for p in self.env['product.product'].browse(list(prod_ids))}

        # below minimum (reorder rules)
        low_rows = []
        Orderpoint = self.env['stock.warehouse.orderpoint']
        for op in Orderpoint.search([('company_id', 'in', cids), ('active', '=', True)]):
            qty = op.qty_on_hand if 'qty_on_hand' in Orderpoint._fields else onhand.get(op.product_id.id, 0.0)
            if qty < op.product_min_qty:
                low_rows.append({'name': op.product_id.display_name, 'loc': op.location_id.display_name,
                                 'onhand': qty, 'min': op.product_min_qty})
        low_rows.sort(key=lambda r: r['onhand'] - r['min'])

        stagnant = [pid for pid, q in onhand.items() if q > 0 and out.get(pid, 0.0) == 0.0]
        stagnant.sort(key=lambda pid: -onhand[pid])

        cards = [
            self._card('إجمالي الكميات بالمخزون', total_onhand, None, 'number'),
            self._card('الكميات المنصرفة خلال الفترة', total_out, prev_out_total, 'number', 'up'),
            self._card('معدل دوران المخزون (مرة)', turnover, prev_turnover, 'number', 'up'),
            self._card('أيام التغطية', cover_days, None, 'days'),
            self._card('أصناف تحت الحد الأدنى', len(low_rows), None, 'number'),
            self._card('أصناف راكدة (لا حركة)', len(stagnant), None, 'number'),
        ]

        wh_rows = []
        for wid in sorted(set(wh_onhand) | set(wh_out), key=lambda w: -wh_onhand.get(w, 0.0)):
            oh, ot = wh_onhand.get(wid, 0.0), wh_out.get(wid, 0.0)
            wh_rows.append({'name': wh_names.get(wid, 'بدون مستودع'), 'onhand': oh, 'out': ot,
                            'turnover': ot / oh if oh > 0 else 0.0})

        move_rows = []
        for pid in sorted(out, key=lambda p: -out[p])[:20]:
            oh, ot = onhand.get(pid, 0.0), out[pid]
            move_rows.append({'name': names.get(pid, ''), 'onhand': oh, 'out': ot,
                              'turnover': ot / oh if oh > 0 else 0.0,
                              'days': days * oh / ot if ot > 0 and oh > 0 else None})
        stagnant_rows = [{'name': names.get(pid, ''), 'onhand': onhand[pid]} for pid in stagnant[:15]]

        tables = [
            {'title': 'المخزون ودورانه حسب المستودع', 'columns': [
                self._col('name', 'المستودع', 'text'), self._col('onhand', 'المتوفر'),
                self._col('out', 'المنصرف'), self._col('turnover', 'الدوران')], 'rows': wh_rows},
            {'title': 'أعلى 20 صنف حركة', 'columns': [
                self._col('name', 'الصنف', 'text'), self._col('onhand', 'المتوفر'),
                self._col('out', 'المنصرف'), self._col('turnover', 'الدوران'),
                self._col('days', 'أيام التغطية', 'days')], 'rows': move_rows},
            {'title': 'أصناف تحت الحد الأدنى', 'columns': [
                self._col('name', 'الصنف', 'text'), self._col('loc', 'الموقع', 'text'),
                self._col('onhand', 'المتوفر'), self._col('min', 'الحد الأدنى')], 'rows': low_rows[:15]},
            {'title': 'أصناف راكدة (متوفرة بدون حركة في الفترة)', 'columns': [
                self._col('name', 'الصنف', 'text'), self._col('onhand', 'المتوفر')], 'rows': stagnant_rows},
        ]
        return cards, tables
