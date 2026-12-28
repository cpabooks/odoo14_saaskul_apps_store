# -*- coding: utf-8 -*-
import re

from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    timesheet_emp_code = fields.Char(
        string='Emp ID', copy=False, groups='hr.group_hr_user',
        help='Code shown in the timesheet grid, Excel and Print.')
    labour_supplier_id = fields.Many2one(
        'res.partner', string='Labour Supplier', groups='hr.group_hr_user',
        help='The employee is listed under this supplier in the supplier timesheet.')
    timesheet_whatsapp = fields.Char(
        string='Timesheet WhatsApp', copy=False, groups='hr.group_hr_user',
        help='Number for the timesheet picture. Empty: the mobile or work phone is used.')

    def _tsm_info(self):
        """Emp ID, designation and supplier of an employee for the grid."""
        self.ensure_one()
        employee = self.sudo()
        name = (employee.name or '').strip()
        code = (employee.timesheet_emp_code or '').strip()
        if not code:
            # Code written in front of the name: "EMP-012 JOHN"
            match = re.match(r'^[A-Za-z]{2,}-\d+', name)
            code = match.group(0) if match else ''
        for field_name in ('registration_number', 'barcode'):
            if not code and field_name in employee._fields:
                code = (employee[field_name] or '').strip()
        supplier = employee.labour_supplier_id
        return {
            'code': code,
            'desig': (employee.job_id.name or employee.job_title or '').strip(),
            # -1: no supplier on the employee
            'supplier': [supplier.id, (supplier.name or '').strip()] if supplier else [-1, 'No Supplier'],
        }

    def _tsm_phone(self):
        self.ensure_one()
        employee = self.sudo()
        partner = employee.address_home_id or employee.user_id.partner_id
        for value in (employee.timesheet_whatsapp, employee.mobile_phone, employee.work_phone,
                      partner.mobile, partner.phone):
            if (value or '').strip():
                return value.strip()
        return ''
