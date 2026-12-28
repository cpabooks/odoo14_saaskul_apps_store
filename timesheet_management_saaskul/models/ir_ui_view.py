# -*- coding: utf-8 -*-
from odoo import fields, models


class IrUiView(models.Model):
    _inherit = 'ir.ui.view'

    type = fields.Selection(selection_add=[('ts_sheet', 'Timesheet Sheet')])


class IrActionsActWindowView(models.Model):
    _inherit = 'ir.actions.act_window.view'

    view_mode = fields.Selection(
        selection_add=[('ts_sheet', 'Timesheet Sheet')],
        ondelete={'ts_sheet': 'cascade'},
    )
