# -*- coding: utf-8 -*-
from odoo import fields, models


class TimesheetSheetRemoved(models.Model):
    """Remove Employee: the employee is not listed under the project from
    ``date_from`` on, until time is recorded there again."""
    _name = 'timesheet.sheet.removed'
    _description = 'Employee removed from a timesheet project'

    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade')
    project_id = fields.Many2one('project.project', required=True, index=True, ondelete='cascade')
    date_from = fields.Date(required=True)

    _sql_constraints = [
        ('employee_project_uniq', 'unique(employee_id, project_id)',
         'This employee is already removed from this project.'),
    ]
