# -*- coding: utf-8 -*-

from odoo import api, models


class ReportDailyControlReport(models.AbstractModel):
    _name = 'report.daily_reports_saaskul.daily_control_report_template'
    _description = 'Daily Control Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        wizard = self.env['daily.control.report.wizard'].browse(data.get('wizard_id'))
        payload = wizard._build_report_payload()
        return {
            'doc_ids': wizard.ids,
            'doc_model': 'daily.control.report.wizard',
            'docs': wizard,
            'report': payload,
        }
