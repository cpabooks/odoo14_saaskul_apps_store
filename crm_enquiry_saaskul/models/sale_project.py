from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    business_unit_id = fields.Many2one('enquiry.business.unit', index=True, domain="[('company_id', '=', company_id)]")
    estimation_id = fields.Many2one('enquiry.estimation', readonly=True, copy=False, index=True)
    is_demo = fields.Boolean(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('opportunity_id') and not vals.get('business_unit_id'):
                vals['business_unit_id'] = self.env['crm.lead'].browse(vals['opportunity_id']).business_unit_id.id
        return super().create(vals_list)


class ProjectProject(models.Model):
    _inherit = 'project.project'

    business_unit_id = fields.Many2one('enquiry.business.unit', index=True, tracking=True)
    enquiry_id = fields.Many2one('crm.lead', 'Enquiry', copy=False, index=True)
    is_demo = fields.Boolean(readonly=True, copy=False)

    @api.onchange('business_unit_id')
    def _onchange_business_unit(self):
        if self.business_unit_id:
            self.company_id = self.business_unit_id.company_id
