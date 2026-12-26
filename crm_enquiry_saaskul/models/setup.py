from odoo import api, models


class EnquirySetup(models.AbstractModel):
    _name = 'enquiry.setup'
    _description = 'Enquiry CRM Setup'

    @api.model
    def after_install(self):
        """Budget Approval sits between Qualified and Proposition. Your own stage names are never changed."""
        stage = self.env.ref('crm.stage_lead3', raise_if_not_found=False)
        if stage and stage.sequence == 3:
            stage.sequence = 4
