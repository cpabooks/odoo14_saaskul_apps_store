import base64
import io

import openpyxl

from odoo import fields, models
from odoo.exceptions import UserError

from ..tools.enquiry_xlsx import read_sheet


class EnquiryImport(models.TransientModel):
    _name = 'enquiry.import'
    _description = 'Import Enquiries from Excel'

    file = fields.Binary('Excel File')
    filename = fields.Char()
    update_existing = fields.Boolean('Update enquiries that are already in Odoo')
    result = fields.Text(readonly=True)

    def action_import(self):
        self.ensure_one()
        if not self.file:
            raise UserError('Select the Excel file.')
        try:
            book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(self.file)), data_only=True)
        except Exception as error:
            raise UserError('This is not an Excel file (.xlsx).') from error
        Lead = self.env['crm.lead']
        lines, total = [], 0
        for ws in book.worksheets:
            sheet = Lead._import_sheet(ws.title)
            if not sheet:
                lines.append('%s: no enquiry sheet with this name, not imported' % ws.title)
                continue
            rows = read_sheet(ws, sheet.layout)
            created, updated, skipped = Lead._import_rows(sheet, rows, self.update_existing)
            total += len(rows)
            lines.append('%s: %s new, %s updated, %s already there' % (ws.title, created, updated, skipped))
        if not total:
            raise UserError('No enquiry rows were found.\n%s' % '\n'.join(lines))
        self.write({'result': '\n'.join(lines), 'file': False})
        return {'type': 'ir.actions.act_window', 'name': 'Import Enquiries from Excel', 'res_model': self._name,
                'res_id': self.id, 'views': [(False, 'form')], 'target': 'new'}

    def action_done(self):
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}
