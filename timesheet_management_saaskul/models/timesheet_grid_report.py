# -*- coding: utf-8 -*-
"""Excel, Print and WhatsApp picture of the timesheet grid: always the saved
hours of the period and filters on the screen."""
import base64
import re
from collections import OrderedDict
from io import BytesIO

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .domain import domain_and
from .timesheet_picture import employee_month_picture

SIGNATURES = ['Prepared By (Admin)', 'Checked By (Accounts)', 'Approved By / Authorized Signature']


def hours_label(hours):
    """10.0 = 10, 10.5 = 10.5"""
    return ('%.2f' % hours).rstrip('0').rstrip('.') if abs(hours) > 0.00001 else ''


def hours_clock(hours):
    """10.75 = 10:45 like the grid; 10.0 = 10"""
    minutes = int(round((hours or 0.0) * 60))
    whole, rest = divmod(abs(minutes), 60)
    return '%s%s%s' % ('-' if minutes < 0 else '', whole, ':%02d' % rest if rest else '') if minutes else ''


class AccountAnalyticLine(models.Model):
    _inherit = 'account.analytic.line'

    # ------------------------------------------------------------------
    # Sheets: one per project (Clients) or per supplier (Suppliers)
    # ------------------------------------------------------------------
    @api.model
    def _tsm_segments(self, cells, cols):
        """Day cells of a row; JOINED / REMOVED days in a row are one cell."""
        segments = []
        for cell, col in zip(cells, cols):
            hours = cell['v'] if cell['v'] > 0.00001 else 0.0
            label = hours_label(hours) or cell['l'] or ('OFF' if col['off'] else '')
            label = {'R': 'REMOVED', 'J': 'JOINED'}.get(label, label)
            if label in ('JOINED', 'REMOVED') and segments and segments[-1]['label'] == label:
                segments[-1]['colspan'] += 1
                continue
            segments.append({
                'label': label,
                'hours': hours,
                'colspan': 1,
                'gray': label in ('OFF', 'A', 'M'),
                'status': bool(label and not hours),
            })
        return segments

    @api.model
    def _tsm_sheets(self, params, section_id=False):
        """Sheets of the grid on the screen. Only employees with time or status."""
        params = dict(params or {}, group_by=False, keep=False)
        data = self.tsm_read(**params)
        start, end = fields.Date.to_date(data['start']), fields.Date.to_date(data['end'])
        client = data['mode'] == 'client'
        by_supplier = not client and not data['project_first']
        if (start.year, start.month) == (end.year, end.month):
            month = '%s / %s' % (start.month, start.year)
        else:
            month = '%s / %s - %s / %s' % (start.month, start.year, end.month, end.year)
        sheets = []
        for section in data['sections']:
            if section_id and section['id'] != section_id:
                continue
            groups = OrderedDict()
            if data['project_first']:
                rows = section['rows']
            else:
                rows = sorted(section['rows'], key=lambda row: (not row['desig'], row['desig'].upper()))
            for row in rows:
                name = row['supplier'][1] if data['project_first'] else row['desig'] or _('No Trade')
                groups.setdefault(name.upper(), {'name': name, 'hours': False, 'rows': []})['rows'].append(row)
            line_no, day_hours = 0, [0.0] * len(data['cols'])
            for group in groups.values():
                lines = []
                for row in group['rows']:
                    line_no += 1
                    hours = [max(cell['v'], 0.0) for cell in row['cells']]
                    day_hours = [total + value for total, value in zip(day_hours, hours)]
                    lines.append({
                        'no': line_no,
                        'name': row['name'],
                        'code': row['code'],
                        'trade': row['desig'],
                        'project': row['project'][1],
                        'segments': self._tsm_segments(row['cells'], data['cols']),
                        'total': sum(hours),
                    })
                group['rows'] = lines
                if data['project_first']:
                    group['hours'] = sum(line['total'] for line in lines)
            company = self.env.company.sudo()
            if by_supplier:
                party = (_('Supplier Name:'), section['name'])
                site = ', '.join(OrderedDict.fromkeys(row['project'][1] for row in section['rows']))
            else:
                project = self.env['project.project'].sudo().browse(section['id'])
                company = project.company_id or company
                party = (_('Customer:'), project.partner_id.name or '')
                site = section['name']
            sheets.append({
                'name': section['name'],
                'title': _('CLIENT TIMESHEET') if client else _('SUPPLIER TIMESHEET'),
                'company': company,
                'info': [party, (_('Month:'), month), (_('Period:'), '%s - %s' % (start, end))],
                'site': (_('Work Site / Project location:'), site),
                'show_project': by_supplier,
                'days': [{'n': col['day'], 'wd': col['dow']} for col in data['cols']],
                'groups': list(groups.values()),
                'day_totals': [hours_label(hours) for hours in day_hours],
                'day_hours': day_hours,
                'total': sum(day_hours),
                'signatures': SIGNATURES,
            })
        label = self._tsm_period_label(start, end)
        if not sheets:
            raise UserError(_('No time recorded in %s.') % label)
        return sheets, label

    @api.model
    def tsm_print(self, params, section_id=False):
        """Page to print (A4 landscape)."""
        sheets, label = self._tsm_sheets(params, section_id)
        html = self.env['ir.ui.view']._render_template(
            'timesheet_management_saaskul.timesheet_sheet_print', {
                'sheets': sheets, 'title': sheets[0]['title'].title(), 'month_label': label})
        return html.decode() if isinstance(html, bytes) else html

    # ------------------------------------------------------------------
    # Excel
    # ------------------------------------------------------------------
    @api.model
    def tsm_excel(self, params, section_id=False):
        from openpyxl import Workbook
        sheets, label = self._tsm_sheets(params, section_id)
        workbook = Workbook()
        workbook.remove(workbook.active)
        used = set()
        for sheet in sheets:
            base = re.sub(r"[\\/*?:\[\]]", ' ', sheet['name'] or 'Project').strip(" '") or 'Project'
            name, count = base[:31].strip(" '"), 1
            while name.lower() in used:
                count += 1
                suffix = ' (%s)' % count
                name = base[:31 - len(suffix)] + suffix
            used.add(name.lower())
            self._tsm_write_sheet(workbook.create_sheet(name), sheet)
        buffer = BytesIO()
        workbook.save(buffer)
        parts = [sheets[0]['title'].title()] + ([sheets[0]['name']] if section_id else []) + [label]
        slug = re.sub(r'[^\w\-]+', '_', '_'.join(parts)).strip('_')
        return {
            'filename': '%s.xlsx' % slug[:120],
            'data': base64.b64encode(buffer.getvalue()).decode(),
        }

    @api.model
    def _tsm_write_sheet(self, ws, sheet):
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.page import PageMargins

        side = Side(style='thin', color='000000')
        box = Border(left=side, right=side, top=side, bottom=side)
        normal, bold = Font(name='Calibri', size=9), Font(name='Calibri', size=9, bold=True)
        light, gray, yellow = (PatternFill('solid', fgColor=color) for color in ('F0F0F0', 'D3D3D3', 'FFFF00'))
        left = Alignment(horizontal='left', vertical='center', wrap_text=True)
        centre = Alignment(horizontal='center', vertical='center', wrap_text=True)
        right = Alignment(horizontal='right', vertical='center', shrink_to_fit=True)

        def put(row, col, value, font=normal, fill=None, align=left, number_format=None, col2=None, border=True):
            col2 = max(col2 or col, col)
            if col2 > col:
                ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col2)
            cell = ws.cell(row=row, column=col)
            if isinstance(value, str):
                # Always text: a name that starts with = is not a formula
                cell.value = value
                cell.data_type = 's'
            elif value is not None:
                cell.value = value
            cell.alignment = align
            if number_format:
                cell.number_format = number_format
            for index in range(col, col2 + 1):
                part = ws.cell(row=row, column=index)
                part.font = font
                if border:
                    part.border = box
                if fill:
                    part.fill = fill

        def hours_format(hours):
            decimals = hours_label(hours).partition('.')[2]
            return '0.' + '0' * len(decimals) if decimals else '0'

        heads = ['Sr', 'Worker Name', 'Code', 'Trade'] + (['Project'] if sheet['show_project'] else [])
        day_col = len(heads) + 1
        total_col = day_col + len(sheet['days'])

        company, partner = sheet['company'], sheet['company'].partner_id
        address = [partner.street, partner.street2, partner.city, partner.state_id.name, partner.country_id.name]
        put(1, 1, company.name or '', Font(name='Calibri', bold=True, size=13), col2=4, border=False,
            align=Alignment(horizontal='left', vertical='center'))
        put(1, 5, '\n'.join(part for part in address if part), col2=total_col, border=False,
            align=Alignment(horizontal='right', vertical='center', wrap_text=True))
        ws.row_dimensions[1].height = 48
        put(2, 1, sheet['title'], Font(name='Calibri', bold=True, size=16), col2=total_col, border=False,
            align=centre)
        ws.row_dimensions[2].height = 22
        width = total_col // 3
        for index, (label, value) in enumerate(sheet['info']):
            first = 1 + index * width
            put(3, first, '%s %s' % (label, value), col2=total_col if index == 2 else first + width - 1)
        put(4, 1, '%s %s' % sheet['site'], col2=total_col)
        ws.row_dimensions[3].height = ws.row_dimensions[4].height = 18

        row = 6
        heads += ['%s\n%s' % (day['n'], day['wd']) for day in sheet['days']] + ['Total Hrs']
        for col, head in enumerate(heads, start=1):
            put(row, col, head, Font(name='Calibri', bold=True, size=8), yellow if col == total_col else light, centre)
        ws.row_dimensions[row].height = 30
        ws.print_title_rows = '%s:%s' % (row, row)
        row += 1
        ws.freeze_panes = ws.cell(row=row, column=day_col)
        for group in sheet['groups']:
            if group['hours'] is False:
                put(row, 1, group['name'], bold, light, col2=total_col)
            else:
                put(row, 1, group['name'], bold, light, col2=total_col - 1)
                put(row, total_col, group['hours'], bold, yellow, right, '0.00')
            row += 1
            for line in group['rows']:
                identity = [line['no'], line['name'], line['code'], line['trade']]
                if sheet['show_project']:
                    identity.append(line['project'])
                for col, value in enumerate(identity, start=1):
                    put(row, col, value, align=centre if col == 1 else left)
                col = day_col
                for segment in line['segments']:
                    last = col + segment['colspan'] - 1
                    if segment['hours']:
                        put(row, col, segment['hours'], Font(name='Calibri', size=11), align=right,
                            number_format=hours_format(segment['hours']))
                    else:
                        put(row, col, segment['label'] or None, Font(name='Calibri', size=8, bold=True, color='FF0000'),
                            gray if segment['gray'] else None,
                            Alignment(horizontal='center', vertical='center', shrink_to_fit=True), col2=last)
                    col = last + 1
                put(row, total_col, line['total'], fill=yellow, align=right, number_format='0.00')
                # Two lines for a long name or project
                long_text = len(line['name']) > 30 or len(line['trade']) > 14 or (
                    sheet['show_project'] and len(line['project']) > 32)
                ws.row_dimensions[row].height = 25 if long_text else 16
                row += 1
        put(row, 1, 'GRAND TOTAL HOURS', bold, light, col2=day_col - 1)
        for index, hours in enumerate(sheet['day_hours']):
            put(row, day_col + index, hours or None, bold, light, right, hours_format(hours))
        put(row, total_col, sheet['total'], bold, yellow, right, '0.00')
        row += 2
        note_col = min(16, total_col)
        put(row, 1, 'Note:', bold, col2=note_col)
        put(row + 1, 1, None, col2=note_col)
        ws.row_dimensions[row + 1].height = 48
        row += 4
        for index, label in enumerate(sheet['signatures']):
            first = 1 + index * width
            put(row, first, label, bold, col2=total_col if index == 2 else first + width - 1, border=False,
                align=Alignment(horizontal='left', vertical='top'))

        ws.page_setup.orientation = 'landscape'
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.45, bottom=0.4)
        widths = [4.5, 28, 12, 14] + ([30] if sheet['show_project'] else [])
        widths += [5.2] * len(sheet['days']) + [12]
        for col, value in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(col)].width = value

    # ------------------------------------------------------------------
    # WhatsApp
    # ------------------------------------------------------------------
    @api.model
    def tsm_whatsapp(self, params, project_id, employee_id):
        """WA button: picture of the employee's month and the number."""
        if not self.env.user.has_group('hr_timesheet.group_hr_timesheet_approver'):
            raise UserError(_('Only a timesheet approver can send the timesheet of an employee.'))
        params = dict(params or {}, mode='client', project_first=False, group_by=False, keep=False, span='month')
        params['domain'] = domain_and([params.get('domain') or [], [
            ('project_id', '=', int(project_id)), ('employee_id', '=', int(employee_id))]])
        data = self.tsm_read(**params)
        employee = self.env['hr.employee'].browse(int(employee_id))
        month = self._tsm_period_label(
            fields.Date.to_date(data['start']), fields.Date.to_date(data['end']))
        if not data['sections']:
            raise UserError(_('%s has no time recorded in %s.') % (employee.sudo().name, month))
        row = data['sections'][0]['rows'][0]
        days = []
        for cell, col in zip(row['cells'], data['cols']):
            days.append({
                'date': fields.Date.to_date(col['date']),
                'display': hours_clock(cell['v']) or cell['l'] or ('off' if col['off'] else ''),
                'leave': not cell['v'] and cell['l'] in ('A', 'M'),
                'off': col['off'] or (not cell['v'] and cell['l'] in ('OFF', 'H')),
            })
        picture = employee_month_picture(
            row['code'], row['name'], row['desig'], month,
            hours_clock(sum(cell['v'] for cell in row['cells'])) or '0', days)
        return {
            'image': 'data:image/png;base64,%s' % base64.b64encode(picture).decode(),
            'phone': employee._tsm_phone(),
            'month': month,
        }

    @api.model
    def tsm_save_whatsapp(self, employee_id, phone):
        """The number typed in the WhatsApp popup is kept on the employee."""
        employee = self.env['hr.employee'].browse(int(employee_id))
        phone = (phone or '').strip()
        if phone and phone != employee._tsm_phone() \
                and employee.check_access_rights('write', raise_exception=False):
            employee.write({'timesheet_whatsapp': phone})
        return True
