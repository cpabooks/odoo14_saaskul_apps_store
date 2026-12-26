import re

from odoo import fields, http
from odoo.exceptions import AccessError, UserError
from odoo.http import content_disposition, request

from ..tools import workbooks

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _ids(text):
    return [int(part) for part in re.findall(r'\d+', text or '')]


class CrmEnquiriesDownload(http.Controller):

    def _file(self, content, name):
        name = re.sub(r'[\\/:*?"<>|]+', '-', name)
        return request.make_response(content, [
            ('Content-Type', XLSX), ('Content-Length', str(len(content))),
            ('Content-Disposition', content_disposition(name)), ('Cache-Control', 'no-store')])

    def _env(self, company_ids):
        return request.env(context=dict(request.env.context, allowed_company_ids=company_ids))

    @http.route('/crm_enquiry_saaskul/estimation/<int:estimation_id>.xlsx', type='http', auth='user')
    def estimation(self, estimation_id, tab=None, **_kw):
        env = self._env(request.env.user.company_ids.ids)
        estimation = env['enquiry.estimation'].browse(estimation_id).exists()
        try:
            estimation.check_access_rights('read')
            estimation.check_access_rule('read')
        except AccessError:
            return request.not_found()
        if not estimation:
            return request.not_found()
        door = estimation.estimation_type == 'door'
        tabs = workbooks.DOOR_TABS if door else workbooks.GENERAL_TABS
        if tab and tab not in tabs:
            return request.not_found()
        try:
            wb = (workbooks.door_workbook(estimation._door_workbook_data()) if door
                  else workbooks.general_workbook(estimation._general_workbook_data()))
        except workbooks.TooLarge as error:
            raise UserError(str(error)) from error
        content = workbooks.single_tab(wb, tabs[tab]) if tab else workbooks.full_file(wb)
        return self._file(content, '%s - %s.xlsx' % (estimation.display_name, tabs[tab] if tab else 'FULL SET'))

    @http.route('/crm_enquiry_saaskul/enquiries.xlsx', type='http', auth='user')
    def enquiries(self, cids=None, sheet=None, ids=None, **_kw):
        # the companies selected in the switcher, limited to those the user may see
        allowed = request.env.user.company_ids.ids
        env = self._env([cid for cid in _ids(cids) if cid in allowed] or request.env.company.ids)
        domain = [('company_id', 'in', env.companies.ids), ('type', '=', 'opportunity')]
        if ids:
            domain.append(('id', 'in', _ids(ids)))
        sheets = env['enquiry.sheet'].search([('company_id', 'in', env.companies.ids)])
        if sheet:
            sheets = sheets.filtered(lambda s: s.id in _ids(sheet))
            if not sheets:
                return request.not_found()
        leads = env['crm.lead'].search(domain, order='receive_date, id')
        tabs = []
        for record in sheets:
            rows = leads.filtered(lambda lead: lead.enquiry_sheet_id == record)
            if rows or not ids:
                tabs.append((record.name, record.layout, [lead._export_row() for lead in rows]))
        loose = leads.filtered(lambda lead: not lead.enquiry_sheet_id)
        if loose and not sheet:
            tabs.append(('OTHER', 'standard', [lead._export_row() for lead in loose]))
        if not tabs:
            tabs.append(('ENQUIRIES', 'standard', []))
        name = tabs[0][0] if len(tabs) == 1 else 'ENQUIRY MONITORING'
        return self._file(workbooks.enquiry_workbook(tabs),
                          '%s %s.xlsx' % (name, fields.Date.context_today(env.user)))
