# -*- coding: utf-8 -*-
#############################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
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
#############################################################################
from odoo import _, models


class ResPartner(models.Model):
    """Smart button on the contact: open the Partner Ledger of the contact."""
    _inherit = 'res.partner'

    def action_open_partner_ledger(self):
        """Open the dynamic Partner Ledger with the partner filter already
        set to this contact (its commercial partner: receivable / payable
        journal items are posted on it)."""
        self.ensure_one()
        partner = self.commercial_partner_id
        action = self.env['ir.actions.actions']._for_xml_id(
            'dynamic_accounts_report.action_partner_ledger')
        action['name'] = _('Account Statement - %s', partner.display_name)
        action['context'] = {'partner_ledger_partner_id': partner.id}
        action['params'] = {'partner_ledger_partner_id': partner.id}
        return action
