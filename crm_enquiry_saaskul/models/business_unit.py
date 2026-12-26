from odoo import api, fields, models


class BusinessUnit(models.Model):
    _name = 'enquiry.business.unit'
    _description = 'Business Unit'
    _order = 'company_id, sequence, id'

    sequence = fields.Integer(default=10)
    code = fields.Char(required=True)
    name = fields.Char(required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    manager_name = fields.Char('Manager')
    manager_title = fields.Char('Manager Title', default='Division Manager')
    manager_user_id = fields.Many2one(
        'res.users', 'Manager Login', help='When set, only this user (or an administrator) gives the Division Manager approval.')
    active = fields.Boolean(default=True)
    color = fields.Integer()
    enquiry_count = fields.Integer(compute='_compute_counts')
    estimation_count = fields.Integer(compute='_compute_counts')
    project_count = fields.Integer(compute='_compute_counts')

    _sql_constraints = [
        ('code_company_uniq', 'unique(code, company_id)', 'This business unit code already exists in the company.')]

    def name_get(self):
        return [(unit.id, '%s - %s' % (unit.code, unit.name) if unit.code and unit.code != unit.name else unit.name)
                for unit in self]

    @api.depends('code', 'name')
    def _compute_display_name(self):
        super()._compute_display_name()

    @api.model
    def _name_search(self, name='', args=None, operator='ilike', limit=100, name_get_uid=None):
        domain = ['|', ('code', operator, name), ('name', operator, name)] if name else []
        return self._search(domain + (args or []), limit=limit, access_rights_uid=name_get_uid)

    def _compute_counts(self):
        for field, model in (('enquiry_count', 'crm.lead'), ('estimation_count', 'enquiry.estimation'),
                             ('project_count', 'project.project')):
            data = {row['business_unit_id'][0]: row['business_unit_id_count'] for row in self.env[model].read_group(
                [('business_unit_id', 'in', self.ids)], ['business_unit_id'], ['business_unit_id'])}
            for unit in self:
                unit[field] = data.get(unit.id, 0)

    def _open(self, xmlid):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('crm_enquiry_saaskul.%s' % xmlid)
        action['domain'] = [('business_unit_id', '=', self.id)]
        action['context'] = {'default_business_unit_id': self.id, 'default_company_id': self.company_id.id}
        return action

    def action_open_enquiries(self):
        return self._open('action_enquiry_all')

    def action_open_estimations(self):
        return self._open('action_estimation')

    def action_open_projects(self):
        return self._open('action_bu_projects')

    def action_new_project(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'New Project', 'res_model': 'project.project',
                'views': [(self.env.ref('project.edit_project').id, 'form')],
                'context': {'default_business_unit_id': self.id, 'default_company_id': self.company_id.id}}


class EnquirySheet(models.Model):
    """One tab of the enquiry monitoring workbook."""
    _name = 'enquiry.sheet'
    _description = 'Enquiry Sheet'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, help='Tab name in the Excel workbook.')
    ref_code = fields.Char('Reference Code', required=True, default='OPS', help='Used in ENQ/<code>/<year>/<number>.')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    business_unit_id = fields.Many2one('enquiry.business.unit', domain="[('company_id', '=', company_id)]")
    estimation_type = fields.Selection([('door', 'Door Calculator'), ('general', 'Material / Labour / Overhead')],
                                       default='general', required=True)
    layout = fields.Selection([('standard', 'Full Register'), ('compact', 'Compact Register')],
                              default='standard', required=True)
    keywords = fields.Char('Email Words', help='Comma separated. An incoming email with one of these words goes to this sheet.')
    active = fields.Boolean(default=True)


class EnquirySalesperson(models.Model):
    _name = 'enquiry.salesperson'
    _description = 'Enquiry Sales Person'
    _order = 'name'

    name = fields.Char(required=True)
    user_id = fields.Many2one('res.users', 'Login')
    active = fields.Boolean(default=True)

    _sql_constraints = [('name_uniq', 'unique(name)', 'This sales person already exists.')]

    @api.model
    def _get_by_name(self, name):
        name = ' '.join(str(name or '').split()).strip()
        if not name:
            return self
        found = self.with_context(active_test=False).search([('name', '=ilike', name)], limit=1)
        return found or self.create({'name': name.title() if name.isupper() or name.islower() else name})
