# -*- coding: utf-8 -*-
from collections import OrderedDict

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html_escape

from .domain import domain_and

DAY_CODES = [
    ('A', 'A - Absent'),
    ('M', 'M - Medical Leave'),
    ('H', 'H - Holiday'),
    ('OFF', 'OFF - Weekly Off'),
    ('JOINING', 'J - Joining'),
    ('REMOVED', 'R - Removed'),
]
DAY_LABELS = {'JOINING': 'J', 'REMOVED': 'R'}
# An employee stays listed this number of months after the last time recorded.
KEEP_MONTHS = 2


class AccountAnalyticLine(models.Model):
    _inherit = 'account.analytic.line'

    timesheet_day_code = fields.Selection(
        DAY_CODES, string='ATN Status', copy=False,
        help='Attendance status of a day without hours.')

    @api.onchange('unit_amount')
    def _onchange_unit_amount_day_code(self):
        if self.unit_amount and self.timesheet_day_code:
            self.timesheet_day_code = False

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------
    @api.model
    def _tsm_period(self, anchor, span):
        """First and last day of the month or week of ``anchor``."""
        anchor = fields.Date.to_date(anchor) or fields.Date.context_today(self)
        if span == 'week':
            first = int(self.env['res.lang']._lang_get(self.env.user.lang or 'en_US').week_start or 7) - 1
            start = anchor - relativedelta(days=(anchor.weekday() - first) % 7)
            return start, start + relativedelta(days=6)
        return anchor.replace(day=1), anchor + relativedelta(day=31)

    @api.model
    def _tsm_off_days(self, start, end):
        """Days without working hours in the calendar of the company."""
        calendar = self.env.company.resource_calendar_id.sudo()
        worked = {int(day) for day in calendar.attendance_ids.mapped('dayofweek')}
        days = [start + relativedelta(days=i) for i in range((end - start).days + 1)]
        return {day for day in days if worked and day.weekday() not in worked}

    def _tsm_locked(self):
        """Validated lines, and the lines made by a leave, are read only."""
        self.ensure_one()
        return bool(
            ('validated' in self._fields and self.validated)
            or ('holiday_id' in self._fields and self.holiday_id)
            or ('global_leave_id' in self._fields and self.global_leave_id)
        )

    @api.model
    def _tsm_can_edit(self):
        return self.env.user.has_group('hr_timesheet.group_hr_timesheet_approver') \
            and self.check_access_rights('create', raise_exception=False) \
            and self.check_access_rights('write', raise_exception=False)

    @api.model
    def _tsm_kept_rows(self, domain, start, end, present):
        """(project, employee) with time in the months before the period, so that
        the employees of a project are there when a new month starts."""
        today = fields.Date.context_today(self)
        if end < today + relativedelta(months=-1, day=1):
            # Past period: only who has time there
            return []
        window = domain_and([domain, [
            ('date', '>=', start + relativedelta(months=-KEEP_MONTHS, day=1)), ('date', '<=', end),
            ('employee_id.active', '=', True), ('project_id.active', '=', True),
            '|', ('unit_amount', '!=', 0), ('timesheet_day_code', '!=', False),
        ]])
        hidden = {
            (rec.project_id.id, rec.employee_id.id): rec.date_from
            for rec in self.env['timesheet.sheet.removed'].sudo().search([('date_from', '<=', end)])
        }
        rows, seen = [], set(present)
        for last in self.search(window, order='date desc, id desc'):
            # First line of a key: the last time recorded
            key = (last.project_id.id, last.employee_id.id)
            if key in seen:
                continue
            seen.add(key)
            if last.timesheet_day_code == 'REMOVED' or (key in hidden and last.date < hidden[key]):
                continue
            rows.append(key)
        return rows

    @api.model
    def _tsm_group_label(self, line, group_by):
        """(id, name) of the section of a line for a Group By of the search bar."""
        name, _sep, interval = group_by.partition(':')
        field = self._fields[name]
        value = line[name]
        if field.type in ('date', 'datetime'):
            if not value:
                return 'none', _('Undefined')
            day = fields.Date.to_date(value)
            if interval == 'day':
                label = day.strftime('%d %b %Y')
            elif interval == 'week':
                label = 'W%s %s' % (day.isocalendar()[1], day.isocalendar()[0])
            elif interval == 'quarter':
                label = 'Q%s %s' % ((day.month + 2) // 3, day.year)
            elif interval == 'year':
                label = str(day.year)
            else:
                label = day.strftime('%B %Y')
            return label, label
        if field.type == 'many2one':
            return (value.id, value.sudo().display_name) if value else ('none', _('Undefined'))
        if field.type == 'selection':
            value = dict(field._description_selection(self.env)).get(value)
        return str(value or 'none'), str(value or _('Undefined'))

    @api.model
    def tsm_read(self, domain, anchor=False, span='month', mode='client', project_first=False,
                    group_by=False, keep=True):
        """Data of the grid.

        mode ``client``: a section is a project. mode ``supplier``: a section is
        the supplier of the employee, or the project with ``project_first`` (rows
        sorted by supplier). ``group_by``: a section is a value of that field.
        """
        start, end = self._tsm_period(anchor, span)
        base = domain_and([domain or [], [('project_id', '!=', False), ('employee_id', '!=', False)]])
        by_supplier = mode == 'supplier'
        if group_by and (group_by == 'project_id' or group_by.split(':')[0] not in self._fields):
            group_by = False

        # {(section or None, project, employee): {day: cell}}
        rows = OrderedDict()
        labels = {}
        for line in self.search(domain_and([
                base, [('date', '>=', start), ('date', '<=', end)]]), order='date, id'):
            section = None
            if group_by:
                section, label = self._tsm_group_label(line, group_by)
                labels[section] = label
            cell = rows.setdefault((section, line.project_id.id, line.employee_id.id), {}).setdefault(
                line.date, {'v': 0.0, 'l': '', 'ro': False})
            cell['v'] += line.unit_amount or 0.0
            code = line.timesheet_day_code
            cell['l'] = DAY_LABELS.get(code, code) or cell['l']
            cell['ro'] = cell['ro'] or line._tsm_locked()
        # Lines at 0:00 without a status do not keep an employee in the list
        rows = OrderedDict(
            (key, days) for key, days in rows.items()
            if any(cell['v'] or cell['l'] for cell in days.values()))
        if keep and not group_by:
            for key in self._tsm_kept_rows(base, start, end, {key[1:] for key in rows}):
                rows[(None,) + key] = {}

        off_days = self._tsm_off_days(start, end)
        today = fields.Date.context_today(self)
        cols = []
        day = start
        while day <= end:
            cols.append({
                'date': fields.Date.to_string(day), 'dow': day.strftime('%a'), 'day': day.day,
                'title': day.strftime('%A, %d %b %Y'),
                'today': day == today, 'off': day in off_days,
            })
            day += relativedelta(days=1)
        days = [fields.Date.to_date(col['date']) for col in cols]

        projects = self.env['project.project'].sudo().with_context(active_test=False).search(
            [('id', 'in', list({key[1] for key in rows}))])
        project_order = {project.id: index for index, project in enumerate(projects)}
        project_names = {project.id: project.display_name or '' for project in projects}
        employees = {
            employee.id: dict(employee._tsm_info(), id=employee.id, name=employee.name or '')
            for employee in self.env['hr.employee'].sudo().browse(list({key[2] for key in rows}))
        }

        def supplier_key(supplier):
            return supplier[0] == -1, supplier[1].lower(), supplier[0]

        sections = {}
        for (section, project_id, employee_id), cells in rows.items():
            info = employees[employee_id]
            if group_by:
                label, order = (section, labels[section]), 0
            elif by_supplier and not project_first:
                label, order = tuple(info['supplier']), supplier_key(info['supplier'])
            else:
                label, order = (project_id, project_names[project_id]), project_order[project_id]
            sections.setdefault(label, {'order': order, 'rows': []})['rows'].append(dict(
                info, project=[project_id, project_names[project_id]],
                cells=[self._tsm_cell(cells.get(day)) for day in days]))
        result = []
        for label, section in sorted(sections.items(), key=lambda item: item[1]['order']):
            def row_key(row):
                name = row['name'].lower()
                if by_supplier and project_first:
                    return supplier_key(row['supplier']), name
                return name, row['project'][1].lower()
            result.append({'id': label[0], 'name': label[1], 'rows': sorted(section['rows'], key=row_key)})
        return {
            'start': fields.Date.to_string(start),
            'end': fields.Date.to_string(end),
            'span': 'week' if span == 'week' else 'month',
            'mode': mode,
            'project_first': bool(by_supplier and project_first and not group_by),
            'grouped': bool(group_by),
            'cols': cols,
            'sections': result,
            'can_open_employee': self.env.user.has_group('hr.group_hr_user'),
            'can_edit': bool(not by_supplier and not group_by and self._tsm_can_edit()),
        }

    @api.model
    def _tsm_cell(self, cell):
        if not cell:
            return {'v': 0.0, 'l': '', 'ro': False}
        return dict(cell, v=round(cell['v'], 4), l='' if cell['v'] else cell['l'])

    @api.model
    def tsm_new_rows(self, project_id, employee_ids):
        """Add a line: the rows to show. Nothing is saved before Save."""
        self._tsm_check_editor()
        project = self.env['project.project'].browse(project_id)
        return [
            dict(employee._tsm_info(), id=employee.id, name=employee.sudo().name or '',
                 project=[project.id, project.display_name])
            for employee in self.env['hr.employee'].browse(employee_ids)
        ]

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------
    @api.model
    def _tsm_check_editor(self):
        if not self._tsm_can_edit():
            raise UserError(_('Only a timesheet approver can change the timesheets of all employees.'))

    @api.model
    def tsm_save(self, changes):
        """Save button. A change holds the final hours, or the status, of one
        day: nothing is added to what is there and no other day is filled."""
        self._tsm_check_editor()
        codes = dict(DAY_CODES)
        todo = OrderedDict()
        for change in changes:
            code = change.get('code') or False
            if code and code not in codes:
                raise UserError(_('Unknown attendance status: %s') % code)
            key = (int(change['project_id']), int(change['employee_id']), fields.Date.to_date(change['date']))
            todo[key] = (0.0 if code else max(float(change.get('hours') or 0.0), 0.0), code)
        if not todo:
            return 0
        days = [key[2] for key in todo]
        existing = {}
        for line in self.search([
            ('project_id', 'in', list({key[0] for key in todo})),
            ('employee_id', 'in', list({key[1] for key in todo})),
            ('date', '>=', min(days)), ('date', '<=', max(days)),
        ]):
            key = (line.project_id.id, line.employee_id.id, line.date)
            existing[key] = existing.get(key, self.browse()) | line
        tasks, vals_list = {}, []
        for key, (hours, code) in todo.items():
            project_id, employee_id, day = key
            lines = existing.get(key, self.browse())
            if any(line._tsm_locked() for line in lines):
                raise UserError(_('%s, %s: this day comes from a leave or is already validated.') % (
                    lines[0].employee_id.sudo().name, day.strftime('%d/%m/%Y')))
            if lines:
                main = lines.sorted('unit_amount', reverse=True)[:1]
                others = (lines - main).filtered(lambda l: l.unit_amount or l.timesheet_day_code)
                if others:
                    others.write({'unit_amount': 0.0, 'timesheet_day_code': False})
                main.write({'unit_amount': hours, 'timesheet_day_code': code})
            elif hours or code:
                if key[:2] not in tasks:
                    # Same task as the last line of the employee in the project
                    tasks[key[:2]] = self.search([
                        ('project_id', '=', project_id), ('employee_id', '=', employee_id),
                        ('task_id', '!=', False), ('task_id.active', '=', True),
                    ], order='date desc, id desc', limit=1).filtered(
                        lambda l: not l._tsm_locked()).task_id.id
                vals_list.append({
                    'name': _('Timesheet'),
                    'project_id': project_id,
                    'task_id': tasks[key[:2]],
                    'employee_id': employee_id,
                    'date': day,
                    'unit_amount': hours,
                    'timesheet_day_code': code,
                })
        if vals_list:
            self.create(vals_list)
        return len(todo)

    @api.model
    def tsm_remove_employee(self, employee_id, project_id, date, delete_time=False):
        """Right click > Remove Employee: take the employee out of the project
        from the month of ``date`` on. With time in that month nothing is done
        before the user confirms (delete_time): the answer tells what is there."""
        self._tsm_check_editor()
        self.check_access_rights('unlink')
        month = fields.Date.to_date(date).replace(day=1)
        base = [('employee_id', '=', employee_id), ('project_id', '=', project_id)]
        lines = self.search(
            base + [('date', '>=', month), ('date', '<=', month + relativedelta(day=31))], order='date')
        worked = lines.filtered('unit_amount')
        marked = lines.filtered('timesheet_day_code') - worked
        info = {
            'removed': False,
            'month': month.strftime('%b %Y'),
            'days': len(set(worked.mapped('date'))),
            'hours': round(sum(worked.mapped('unit_amount')), 4),
            'status_days': len(set(marked.mapped('date')) - set(worked.mapped('date'))),
        }
        if (worked or marked) and not delete_time:
            return info
        if any(line._tsm_locked() for line in lines):
            raise UserError(_('Some days of this month come from a leave or are validated: '
                              'the time cannot be deleted.'))
        employee = self.env['hr.employee'].sudo().browse(employee_id)
        project = self.env['project.project'].browse(project_id)
        if worked or marked:
            # Keep a trace of what was deleted on the employee
            employee.message_post(body=_('Timesheet deleted from %s, %s: %s') % (
                html_escape(project.name), info['month'], ', '.join(
                    '%s = %s' % (line.date.strftime('%d/%m'),
                                 round(line.unit_amount, 2) or line.timesheet_day_code or 0)
                    for line in worked | marked)))
        lines.unlink()
        Removed = self.env['timesheet.sheet.removed'].sudo()
        record = Removed.search(base, limit=1)
        if not record:
            Removed.create({'employee_id': employee_id, 'project_id': project_id, 'date_from': month})
        elif record.date_from > month or self.search_count(base + [('date', '>=', record.date_from)]):
            # Else keep the earlier date, or the employee comes back in that month
            record.date_from = month
        return dict(info, removed=True)

    @api.model
    def tsm_add_line_view(self):
        return self.env.ref('timesheet_management_saaskul.timesheet_add_line_form').id

    @api.model
    def tsm_open_lines(self, employee_id, project_id, date_from, date_to, readonly=False):
        """Employee / Project cell: the timesheet lines of the period."""
        employee = self.env['hr.employee'].sudo().browse(employee_id)
        start, end = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
        view = 'timesheet_management_saaskul.%s' % (
            'timesheet_lines_tree_readonly' if readonly else 'timesheet_lines_tree')
        return {
            'type': 'ir.actions.act_window',
            'name': '%s (%s)' % (employee.name, self._tsm_period_label(start, end)),
            'res_model': self._name,
            'view_mode': 'list',
            'views': [(self.env.ref(view).id, 'list')],
            'search_view_id': [self.env.ref('hr_timesheet.hr_timesheet_line_search').id, 'search'],
            'domain': [
                ('employee_id', '=', employee_id), ('project_id', '!=', False),
                ('date', '>=', fields.Date.to_string(start)), ('date', '<=', fields.Date.to_string(end)),
            ],
            'context': {
                'search_default_project_id': project_id,
                'default_project_id': project_id,
                'default_employee_id': employee_id,
                'default_date': fields.Date.to_string(
                    min(max(fields.Date.context_today(self), start), end)),
            },
        }

    @api.model
    def _tsm_period_label(self, start, end):
        if start.day == 1 and end == start + relativedelta(day=31):
            return start.strftime('%B %Y')
        return '%s - %s' % (start.strftime('%d %b %Y'), end.strftime('%d %b %Y'))
