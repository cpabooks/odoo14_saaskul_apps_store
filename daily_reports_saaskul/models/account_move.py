from odoo import api, models, fields, _
from odoo.tools.sql import column_exists, create_column


class AccountMove(models.Model):
    _inherit = 'account.move'

    rent_contract_id = fields.Many2one(
        'rent.contract',
        string='Rent Contract',
        domain="[('is_account_move', '=', False), ('company_id', '=', company_id)]",
    )

    def _auto_init(self):
        if not column_exists(self.env.cr, 'account_move', 'rent_contract_id'):
            create_column(self.env.cr, 'account_move', 'rent_contract_id', 'int4')
        return super()._auto_init()
    def _set_rent_contract_monthly_lines(self):
        get_all_bills = self.env['account.move'].search([
            ('company_id', 'in', list(self.mapped('company_id').ids) or [self.env.company.id]),
            ('rent_contract_id', '!=', False)
        ])

        get_all_bills |= self
        contract_ids = [bill.rent_contract_id.id for bill in get_all_bills]
        get_all_rc = self.env['rent.contract'].search([
            ('company_id', 'in', list(self.mapped('company_id').ids) or [self.env.company.id]),
        ]).ids
        missing = [rc_id for rc_id in get_all_rc if rc_id not in contract_ids]

        self.env['rent.contract'].browse(missing).is_account_move = False

        for rec in self:
            rec.rent_contract_id.is_account_move = True

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        if any(move.rent_contract_id for move in moves):
            moves._set_rent_contract_monthly_lines()
        return moves

    def write(self, vals):
        res = super(AccountMove, self).write(vals)
        if self.env.context.get("skip_rent_contract_flag"):
            return res
        if "rent_contract_id" in vals or any(move.rent_contract_id for move in self):
            self._set_rent_contract_monthly_lines()
        return res
