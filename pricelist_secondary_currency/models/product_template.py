from markupsafe import escape

from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    pricelist_preview_html = fields.Html(
        string="Price per Pricelist",
        compute='_compute_pricelist_preview_html',
        sanitize=False,
    )

    def _compute_pricelist_preview_html(self):
        Item = self.env['product.pricelist.item']
        pricelists = self.env['product.pricelist'].search([('active', '=', True)])
        for template in self:
            blocks = []
            for pricelist in pricelists:
                _price, rule_id = pricelist._get_product_price_rule(template, 1)
                rule = Item.browse(rule_id) if rule_id else Item
                if not rule:
                    continue
                steps = rule._get_preview_steps(template)
                blocks.append(
                    f"<h4>{escape(pricelist.name)}</h4>" + rule._render_preview_steps(steps)
                )
            template.pricelist_preview_html = "".join(blocks) or False
