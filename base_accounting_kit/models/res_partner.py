# -*- coding: utf-8 -*-
#############################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Cybrosys Techno Solutions(<https://www.cybrosys.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
import base64
import io
from datetime import date, timedelta
from types import SimpleNamespace

from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools.misc import formatLang


class ResPartner(models.Model):
    """Inheriting res.partner"""
    _inherit = "res.partner"

    invoice_list = fields.One2many('account.move', 'partner_id',
                                   string="Invoice Details",
                                   readonly=True,
                                   domain=(
                                   [('payment_state', 'in', ('not_paid', 'partial')),
                                    ('move_type', '=', 'out_invoice'),
                                    ('state', '=', 'posted')]))
    total_due = fields.Monetary(compute='_compute_for_followup', store=False,
                                readonly=True)
    next_reminder_date = fields.Date(compute='_compute_for_followup',
                                     store=False, readonly=True)
    total_overdue = fields.Monetary(compute='_compute_for_followup',
                                    store=False, readonly=True)
    followup_status = fields.Selection(
        [('in_need_of_action', 'In need of action'),
         ('with_overdue_invoices', 'With overdue invoices'),
         ('no_action_needed', 'No action needed')],
        string='Followup status',
        )
    followup_level_id = fields.Many2one(
        'followup.line', string='Follow-up Level', copy=False,
        help="Last follow-up level applied to this customer.")
    latest_followup_date = fields.Date(
        string='Latest Follow-up', copy=False, readonly=True,
        help="Date the last follow-up was sent to this customer.")

    warning_stage = fields.Float(string='Warning Amount',
                                 help="A warning message will appear once the "
                                      "selected customer is crossed warning "
                                      "amount. Set its value to 0.00 to"
                                      " disable this feature")
    blocking_stage = fields.Float(string='Blocking Amount',
                                  help="Cannot make sales once the selected "
                                       "customer is crossed blocking amount."
                                       "Set its value to 0.00 to disable "
                                       "this feature")
    due_amount = fields.Float(string="Total Sale",
                              compute="_compute_due_amount")
    active_limit = fields.Boolean("Active Credit Limit", default=False)

    enable_credit_limit = fields.Boolean(string="Credit Limit Enabled",
                                         compute="_compute_enable_credit_limit")

    def _compute_for_followup(self):
        """
        Compute the fields 'total_due', 'total_overdue' , 'next_reminder_date' and 'followup_status'
        """
        for record in self:
            total_due = 0
            total_overdue = 0
            today = fields.Date.today()
            for am in record.invoice_list:
                if am.company_id == self.env.company:
                    amount = am.amount_residual
                    total_due += amount

                    is_overdue = today > am.invoice_date_due if am.invoice_date_due else today > am.date
                    if is_overdue:
                        total_overdue += amount or 0
            min_date = record.get_min_date()
            action = record.action_after() or 0
            if min_date:
                date_reminder = min_date + timedelta(days=action)
                if date_reminder:
                    record.next_reminder_date = date_reminder
            else:
                date_reminder = today
                record.next_reminder_date = date_reminder
            if total_overdue > 0 and date_reminder > today:
                followup_status = "with_overdue_invoices"
            elif total_due > 0 and date_reminder <= today:
                followup_status = "in_need_of_action"
            else:
                followup_status = "no_action_needed"
            record.total_due = total_due
            record.total_overdue = total_overdue
            record.followup_status = followup_status

    def get_min_date(self):
        """Earliest due date among the partner's open invoices (today when
        there is none, or when none of them has a due date)."""
        self.ensure_one()
        today = date.today()
        dates = [d for d in self.invoice_list.mapped('invoice_date_due') if d]
        return min(dates) if dates else today

    def get_delay(self):
        """Retrieve the delay information for follow-up lines associated with the company."""
        delay = """SELECT fl.id, fl.delay
                    FROM followup_line fl
                    JOIN account_followup af ON fl.followup_id = af.id
                    WHERE af.company_id = %s
                    ORDER BY fl.delay;

                    """
        self.env.cr.execute(delay, [self.env.company.id])
        record = self.env.cr.dictfetchall()

        return record

    def action_after(self):
        """Retrieve the delay information for follow-up lines associated with the company and return the delay value if found."""
        lines = self.env['followup.line'].search([(
            'followup_id.company_id', '=', self.env.company.id)])
        if lines:
            record = self.get_delay()
            for i in record:
                return i['delay']

    # ------------------------------------------------------------------
    # Follow-up escalation & sending
    # ------------------------------------------------------------------
    def _get_followup_lines(self):
        """The company's follow-up levels, ordered by delay (model _order)."""
        return self.env['followup.line'].search(
            [('followup_id.company_id', '=', self.env.company.id)])

    def _max_overdue_days(self):
        """Largest number of days any of the partner's open invoices is overdue."""
        self.ensure_one()
        today = fields.Date.context_today(self)
        overdue = []
        for am in self.invoice_list:
            due = am.invoice_date_due or am.date
            if due and due < today:
                overdue.append((today - due).days)
        return max(overdue) if overdue else 0

    def _get_next_followup_line(self):
        """Return the next escalation level due for this partner, or empty.

        Picks levels whose ``delay`` has been reached by the partner's overdue
        days, and returns the first one *beyond* the level already sent."""
        self.ensure_one()
        days = self._max_overdue_days()
        reached = self._get_followup_lines().filtered(lambda l: l.delay <= days)
        if not reached:
            return self.env['followup.line']
        if not self.followup_level_id:
            return reached[0]
        remaining = reached.filtered(
            lambda l: l.delay > self.followup_level_id.delay)
        return remaining[0] if remaining else self.env['followup.line']

    def _followup_letter_report(self):
        return self.env.ref(
            'base_accounting_kit.action_report_followup_letter',
            raise_if_not_found=False)

    def _send_followup(self, followup_line=None):
        """Send the reminder for the (next) due level: email the customer,
        log it in the chatter and advance the partner's follow-up level.
        Shared by the manual button and the scheduled action."""
        default_template = self.env.ref(
            'base_accounting_kit.mail_template_followup',
            raise_if_not_found=False)
        for partner in self:
            line = followup_line or partner._get_next_followup_line()
            if not line:
                continue
            if line.send_email and partner.email:
                template = line.email_template_id or default_template
                if template:
                    template.send_mail(partner.id, force_send=True)
            partner.write({
                'followup_level_id': line.id,
                'latest_followup_date': fields.Date.context_today(partner),
            })
            partner.message_post(
                body=_("Follow-up '%s' sent to %s.") % (line.name, partner.name))
        return True

    def action_send_followup(self):
        """Manual button: send the due follow-up to the selected partner(s)."""
        self._send_followup()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': _('Follow-up sent.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_print_followup_letter(self):
        """Manual button: print the reminder letter (PDF)."""
        self.ensure_one()
        report = self._followup_letter_report()
        if not report:
            raise UserError(_("The follow-up letter report is not available."))
        return report.report_action(self)

    @api.model
    def _cron_send_followups(self):
        """Scheduled action: email the due follow-up to every customer whose
        next escalation level has been reached."""
        today = fields.Date.context_today(self)
        overdue_moves = self.env['account.move'].search([
            ('move_type', '=', 'out_invoice'),
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('state', '=', 'posted'),
            ('invoice_date_due', '<', today),
        ])
        partners = overdue_moves.mapped('partner_id')
        for partner in partners:
            if partner._get_next_followup_line():
                partner._send_followup()

    @api.depends('credit', 'debit')
    def _compute_due_amount(self):
        """Compute function to compute the due amount with the
         credit and debit amount"""
        for rec in self:
            rec.due_amount = rec.credit - rec.debit

    def _compute_enable_credit_limit(self):
        """ Check credit limit is enabled in account settings """
        params = self.env['ir.config_parameter'].sudo()
        customer_credit_limit = params.get_bool('customer_credit_limit',
                                                 default=False)
        for rec in self:
            rec.enable_credit_limit = True if customer_credit_limit else False

    @api.constrains('warning_stage', 'blocking_stage')
    def constrains_warning_stage(self):
        """Constrains functionality used to indicate or raise an
        UserError"""
        for rec in self:
            if rec.active_limit and rec.enable_credit_limit:
                if rec.warning_stage >= rec.blocking_stage:
                    if rec.blocking_stage > 0:
                        raise UserError(_(
                            "Warning amount should be less than Blocking amount"))

    # ------------------------------------------------------------------
    # Customer / supplier statement
    #
    # The statement lists every posted, not fully reconciled receivable
    # (customer) or payable (supplier) journal item of the contact in the
    # company currency: open invoices/bills, partially paid ones, credit
    # notes, unapplied payments and opening entries, with a running balance.
    # ------------------------------------------------------------------
    customer_report_ids = fields.Many2many(
        'account.move.line',
        compute='_compute_customer_report_ids',
        help='Open receivable items of the Customer')
    vendor_statement_ids = fields.Many2many(
        'account.move.line',
        compute='_compute_vendor_statement_ids',
        help='Open payable items of the Vendor')
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id.id,
        help="currency related to Customer or Vendor")

    def _compute_customer_report_ids(self):
        """Open receivable items of the contact (shown in the tab)."""
        for rec in self:
            rec.customer_report_ids = (
                rec._statement_lines('customer')
                if isinstance(rec.id, int) else False)

    def _compute_vendor_statement_ids(self):
        """Open payable items of the contact (shown in the tab)."""
        for rec in self:
            rec.vendor_statement_ids = (
                rec._statement_lines('vendor')
                if isinstance(rec.id, int) else False)

    def _statement_lines(self, kind):
        """Open journal items of the commercial partner (and its child
        contacts) on receivable (``customer``) / payable (``vendor``)
        accounts, in the current company, oldest first."""
        self.ensure_one()
        account_type = ('asset_receivable' if kind == 'customer'
                        else 'liability_payable')
        lines = self.env['account.move.line'].search([
            ('partner_id', 'child_of', self.commercial_partner_id.id),
            ('account_type', '=', account_type),
            ('parent_state', '=', 'posted'),
            ('company_id', '=', self.env.company.id),
            ('reconciled', '=', False),
            ('amount_residual', '!=', 0),
        ], order='date, id')
        currency = self.env.company.currency_id
        return lines.filtered(
            lambda l: not currency.is_zero(l.amount_residual))

    def _statement_title(self, kind):
        return (_('Customer Statement') if kind == 'customer'
                else _('Supplier Statement'))

    def _statement_data(self, kind):
        """Statement payload shared by the PDF, the xlsx and the email.

        Amounts are signed from the point of view of the statement: positive
        means the contact owes us (customer) / we owe the contact (supplier);
        credit notes and payments are negative."""
        self.ensure_one()
        company = self.env.company
        currency = company.currency_id
        digits = currency.decimal_places
        sign = 1 if kind == 'customer' else -1

        def fmt(value):
            return formatLang(self.env, value, digits=digits)

        rows = []
        balance = total_original = 0.0
        for line in self._statement_lines(kind):
            original = sign * (line.debit - line.credit)
            open_amount = sign * line.amount_residual
            balance += open_amount
            total_original += original
            move = line.move_id
            rows.append({
                'date': fields.Date.to_string(line.date) or '',
                'number': move.name or line.name or '',
                'ref': move.ref or move.payment_reference or '',
                'due_date': fields.Date.to_string(
                    line.date_maturity or line.date) or '',
                'original': original,
                'open': open_amount,
                'balance': balance,
                'original_fmt': fmt(original),
                'open_fmt': fmt(open_amount),
                'balance_fmt': fmt(balance),
            })
        return {
            'kind': kind,
            'title': self._statement_title(kind),
            'partner_id': self.id,
            'partner_name': self.commercial_partner_id.display_name,
            'company_name': company.name,
            'currency': currency.name,
            'date': fields.Date.to_string(fields.Date.context_today(self)),
            'lines': rows,
            'total_original': total_original,
            'total_original_fmt': fmt(total_original),
            'balance': balance,
            'balance_fmt': fmt(balance),
        }

    def _check_statement(self, kind, message):
        self.ensure_one()
        if not self._statement_lines(kind):
            raise ValidationError(message)

    def _statement_xlsx_table(self, data):
        """Table for ``account.report.xlsx.mixin`` (same engine as the
        other accounting reports)."""
        columns = [
            {'label': _('Date'), 'width': 12},
            {'label': _('Number'), 'width': 22},
            {'label': _('Reference'), 'width': 28},
            {'label': _('Due Date'), 'width': 12},
            {'label': _('Amount'), 'width': 16, 'num': True},
            {'label': _('Amount Due'), 'width': 16, 'num': True},
            {'label': _('Balance'), 'width': 16, 'num': True},
        ]
        rows = [{'cells': [l['date'], l['number'], l['ref'], l['due_date'],
                           l['original'], l['open'], l['balance']]}
                for l in data['lines']]
        rows.append({'cells': [_('Total'), '', '', '',
                               data['total_original'], data['balance'],
                               data['balance']], 'bold': True})
        return {
            'title': data['title'],
            'meta': [[_('Partner'), data['partner_name']],
                     [_('Company'), data['company_name']],
                     [_('Currency'), data['currency']],
                     [_('Statement Date'), data['date']]],
            'columns': columns,
            'rows': rows,
        }

    def _statement_xlsx_bytes(self, table):
        output = io.BytesIO()
        self.env['account.report.xlsx.mixin'].get_xlsx_report(
            table, SimpleNamespace(stream=output))
        content = output.getvalue()
        output.close()
        return content

    def _statement_print_pdf(self, kind):
        self._check_statement(kind, _("There is no statement to print"))
        return self.env.ref('base_accounting_kit.res_partner_action'
                            ).report_action(self, data={'kind': kind})

    def _statement_print_xlsx(self, kind):
        self._check_statement(kind, _("There is no statement to print"))
        data = self._statement_data(kind)
        return self.env['account.report.xlsx.mixin']._xlsx_action(
            data['title'], self._statement_xlsx_table(data))

    def _statement_share(self, kind, output_format):
        """Email the statement (PDF or xlsx) to the contact."""
        self._check_statement(kind, _("There is no statement to send"))
        if not self.email:
            raise UserError(_("This contact has no email address."))
        data = self._statement_data(kind)
        title = data['title']
        if output_format == 'pdf':
            content = self.env['ir.actions.report']._render_qweb_pdf(
                'base_accounting_kit.res_partner_action', self.ids,
                data={'kind': kind})[0]
            filename, mimetype = '%s.pdf' % title, 'application/pdf'
        else:
            content = self._statement_xlsx_bytes(
                self._statement_xlsx_table(data))
            filename = '%s.xlsx' % title
            mimetype = ('application/vnd.openxmlformats-officedocument'
                        '.spreadsheetml.sheet')
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'type': 'binary',
            'datas': base64.b64encode(content),
            'mimetype': mimetype,
            'res_model': 'res.partner',
            'res_id': self.id,
        })
        body = Markup('<p>%s</p><p>%s</p><p>%s<br/>%s</p>') % (
            _('Dear %s,', self.name),
            _('Please find attached your statement.'),
            _('Best regards,'), self.env.user.name)
        mail_values = {
            'email_to': self.email,
            'subject': title,
            'body_html': body,
            'attachment_ids': [(4, attachment.id)],
        }
        email_from = (self.env.user.email_formatted
                      or self.env.company.partner_id.email_formatted)
        if email_from:
            mail_values['email_from'] = email_from
        self.env['mail.mail'].sudo().create(mail_values).send()
        self.message_post(
            body=_("%(title)s sent by email to %(email)s",
                   title=title, email=self.email),
            attachment_ids=[attachment.id])
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': _('Email Sent Successfully'),
                'type': 'success',
                'sticky': False,
            },
        }

    # customer buttons
    def action_print_pdf(self):
        """Print the customer statement (PDF)."""
        return self._statement_print_pdf('customer')

    def action_print_xlsx(self):
        """Export the customer statement (xlsx)."""
        return self._statement_print_xlsx('customer')

    def action_share_pdf(self):
        """Email the customer statement (PDF)."""
        return self._statement_share('customer', 'pdf')

    def action_share_xlsx(self):
        """Email the customer statement (xlsx)."""
        return self._statement_share('customer', 'xlsx')

    # supplier buttons
    def action_vendor_print_pdf(self):
        """Print the supplier statement (PDF)."""
        return self._statement_print_pdf('vendor')

    def action_vendor_print_xlsx(self):
        """Export the supplier statement (xlsx)."""
        return self._statement_print_xlsx('vendor')

    def action_vendor_share_pdf(self):
        """Email the supplier statement (PDF)."""
        return self._statement_share('vendor', 'pdf')

    def action_vendor_share_xlsx(self):
        """Email the supplier statement (xlsx)."""
        return self._statement_share('vendor', 'xlsx')


class ReportPartnerStatement(models.AbstractModel):
    """Values for the statement PDF. Also makes the report usable from the
    *Print* menu (no ``data``): one statement per contact and per side
    (customer / supplier) that has open items."""
    _name = 'report.base_accounting_kit.res_partner_statement_report_template'
    _description = 'Partner Statement Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        partners = self.env['res.partner'].browse(docids).exists()
        kind = (data or {}).get('kind')
        statements = []
        for partner in partners:
            if kind in ('customer', 'vendor'):
                statements.append(partner._statement_data(kind))
                continue
            built = [partner._statement_data(k)
                     for k in ('customer', 'vendor')]
            statements += [s for s in built if s['lines']] or built[:1]
        return {
            'doc_ids': partners.ids,
            'doc_model': 'res.partner',
            'docs': partners,
            'statements': statements,
        }
