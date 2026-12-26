from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..tools.door_calc import door_cost, round_up
from .door_rate import RATE_FIELDS

BUDGET_LINES = (
    ('material', 'Material Value'), ('panels', 'Electrical Panels'), ('sea_in', 'Sea Freight Charges-Inward'),
    ('customs', 'Customs Duty and Legalisation'), ('packing', 'Packing charges'), ('lc_in', 'LC Charges (Incoming)'),
    ('insurance', 'Insurance Charges'), ('outward', 'Outward Freight (Export Expenses)'),
    ('incentive', 'Project Incentive'), ('travel', 'Business Travel Expenses'), ('testing', 'Testing Charges'),
    ('port', 'Port Charges'), ('transport', 'Transportation Charges'), ('do', 'DO Charges'),
    ('manpower', 'Man Power Charges'), ('lc_out', 'LC Charges (Outgoing)'), ('bank', 'Bank Guarantee Charges'),
    ('air_in', 'Air Freight Charges - Inward'), ('other', 'Other Charges'),
)
OPEN_STATES = ('draft', 'submitted', 'dm_approved')
LOCKED_FIELDS = {'door_line_ids', 'cost_line_ids', 'budget_line_ids', 'overhead_pct', 'margin_pct', 'vat_rate',
                 'price_basis', 'rate_id', 'quote_qty', 'estimation_type', 'partner_id', 'product_line_ids'}


def _new(vals):
    return (0, 0, vals)


class Estimation(models.Model):
    _name = 'enquiry.estimation'
    _description = 'Estimation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char('Quotation Ref.', required=True, copy=False, default='New', index=True)
    revision = fields.Integer(readonly=True, copy=False)
    revision_label = fields.Char('Rev.', compute='_compute_revision_label')
    origin_id = fields.Many2one('enquiry.estimation', 'Revision of', readonly=True, copy=False)
    estimation_type = fields.Selection([('door', 'Door Calculator'), ('general', 'BOM Costing (Final Products)')],
                                       default='general', required=True)
    state = fields.Selection([
        ('draft', 'Estimation'), ('submitted', 'Budget Submitted'), ('dm_approved', 'Division Manager Approved'),
        ('approved', 'Management Approved'), ('quoted', 'Quotation Created'), ('superseded', 'Superseded'),
        ('cancel', 'Cancelled')], default='draft', tracking=True, copy=False, index=True)
    date = fields.Date(default=fields.Date.context_today, required=True)
    lead_id = fields.Many2one('crm.lead', 'Enquiry', index=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    business_unit_id = fields.Many2one('enquiry.business.unit', index=True, domain="[('company_id', '=', company_id)]")
    enquiry_sheet_id = fields.Many2one('enquiry.sheet')
    partner_id = fields.Many2one('res.partner', 'Customer', required=True)
    is_demo = fields.Boolean(readonly=True)
    # cover
    attention = fields.Char()
    tel = fields.Char('Tel')
    email = fields.Char()
    customer_enquiry_ref = fields.Char('Customer Enquiry Ref.')
    project_name = fields.Char('Project Name')
    project_location = fields.Char()
    main_contractor = fields.Char()
    consultant = fields.Char()
    employer = fields.Char('Client / Employer')
    project_stage = fields.Char()
    opportunity_no = fields.Char('Project / Opportunity No.')
    scope = fields.Char(default='Supply of steel doors and frames with hardware')
    price_basis = fields.Selection([('supply', 'Supply Only'), ('install', 'Supply & Installation')],
                                   default='install', required=True)
    delivery_to = fields.Char(default='TBC')
    payment_terms = fields.Char(default='To be mutually agreed')
    validity = fields.Char(default='30 days')
    fire_standard = fields.Char('Fire Rating Standard', default='UL / as per approved details')
    finish = fields.Char(default='Polyester powder coated')
    colour = fields.Char(default='To be confirmed.')
    material_note = fields.Char('Leaf & Frame Material', default='Steel [galvanized type] sheet.')
    prepared_by = fields.Char(default=lambda self: self.env.user.name)
    prepared_title = fields.Char(default='Estimation Engineer')
    approved_by = fields.Char()
    approved_title = fields.Char(default='Division Manager')
    vat_rate = fields.Float('VAT', compute='_compute_vat_rate', store=True, readonly=False, digits=(16, 4))
    # door calculator
    rate_id = fields.Many2one('enquiry.door.rate', 'Rates & Hardware', copy=False, ondelete='restrict')
    rate_note = fields.Text(related='rate_id.note', string='Rate Note')
    door_line_ids = fields.One2many('enquiry.estimation.door', 'estimation_id', copy=True)
    # material / labour / overhead
    cost_line_ids = fields.One2many('enquiry.estimation.cost', 'estimation_id', copy=True,
                                    domain=[('product_line_id', '=', False)])
    overhead_pct = fields.Float('Overhead', default=0.10, digits=(16, 4))
    margin_pct = fields.Float('Margin', default=0.30, digits=(16, 4))
    quote_qty = fields.Float('Quotation Qty', default=1.0)
    quote_uom = fields.Char('Quotation Unit', default='Lot')
    material_total = fields.Monetary(compute='_compute_amounts', store=True)
    labour_total = fields.Monetary(compute='_compute_amounts', store=True)
    overhead_total = fields.Monetary(compute='_compute_amounts', store=True)
    # totals
    total_qty = fields.Float('Total Qty', compute='_compute_amounts', store=True)
    amount_cost = fields.Monetary('Total Cost', compute='_compute_amounts', store=True)
    amount_untaxed = fields.Monetary('Total Amount', compute='_compute_amounts', store=True, tracking=True)
    amount_tax = fields.Monetary('VAT Amount', compute='_compute_amounts', store=True)
    amount_total = fields.Monetary('Total with VAT', compute='_compute_amounts', store=True)
    check_count = fields.Integer('Lines to Check', compute='_compute_amounts', store=True)
    # budget sheet
    budget_line_ids = fields.One2many('enquiry.estimation.budget', 'estimation_id', copy=False)
    budget_total = fields.Monetary(compute='_compute_budget', store=True)
    budget_profit = fields.Monetary('Budgeted Profit', compute='_compute_budget', store=True)
    budget_profit_pct = fields.Float('Budgeted Profit %', compute='_compute_budget', store=True, digits=(16, 4))
    dm_approver_id = fields.Many2one('res.users', 'Division Manager Approval', readonly=True, copy=False)
    dm_approval_date = fields.Datetime(readonly=True, copy=False)
    management_approver_id = fields.Many2one('res.users', 'Management Approval', readonly=True, copy=False)
    management_approval_date = fields.Datetime(readonly=True, copy=False)
    order_ids = fields.One2many('sale.order', 'estimation_id')
    order_count = fields.Integer(compute='_compute_order_count')

    def name_get(self):
        return [(est.id, '%s R%s' % (est.name, est.revision)) for est in self]

    @api.depends('name', 'revision')
    def _compute_display_name(self):
        super()._compute_display_name()

    @api.depends('revision')
    def _compute_revision_label(self):
        for est in self:
            est.revision_label = 'R%s' % est.revision

    @api.depends('order_ids')
    def _compute_order_count(self):
        for est in self:
            est.order_count = len(est.order_ids)

    @api.depends('company_id')
    def _compute_vat_rate(self):
        for est in self:
            tax = est.company_id.sudo().account_sale_tax_id
            est.vat_rate = tax.amount / 100.0 if tax.amount_type == 'percent' else 0.0

    @api.depends('estimation_type', 'vat_rate', 'overhead_pct', 'margin_pct', 'quote_qty', 'door_line_ids.total',
                 'door_line_ids.qty', 'door_line_ids.cost_total', 'door_line_ids.check', 'cost_line_ids.subtotal',
                 'cost_line_ids.kind', 'product_line_ids.total_cost', 'product_line_ids.sale_total',
                 'product_line_ids.material_cost', 'product_line_ids.labour_cost', 'product_line_ids.qty')
    def _compute_amounts(self):
        for est in self:
            costs = {'material': 0.0, 'labour': 0.0, 'overhead': 0.0}
            for line in est.cost_line_ids:
                costs[line.kind or 'material'] += line.subtotal
            other = sum(costs.values())
            other_amount = other * (1 + est.overhead_pct + est.margin_pct)
            for product in est.product_line_ids:
                costs['material'] += product.material_cost * product.qty
                costs['labour'] += product.labour_cost * product.qty
                costs['overhead'] += product.overhead_cost * product.qty
            est.material_total, est.labour_total, est.overhead_total = (
                costs['material'], costs['labour'], costs['overhead'])
            if est.estimation_type == 'door':
                est.total_qty = sum(est.door_line_ids.mapped('qty'))
                est.amount_cost = sum(est.door_line_ids.mapped('cost_total'))
                amount = sum(est.door_line_ids.mapped('total'))
                est.check_count = len(est.door_line_ids.filtered(lambda line: line.check != 'OK'))
            else:
                products = est.product_line_ids
                est.total_qty = sum(products.mapped('qty')) if products else est.quote_qty
                est.amount_cost = other + sum(products.mapped('total_cost'))
                amount = other_amount + sum(products.mapped('sale_total'))
                est.check_count = 0
            untaxed = round_up(amount)
            tax = round_up(untaxed * est.vat_rate)
            est.amount_untaxed, est.amount_tax, est.amount_total = untaxed, tax, untaxed + tax

    @api.depends('budget_line_ids.amount', 'amount_untaxed')
    def _compute_budget(self):
        for est in self:
            est.budget_total = sum(est.budget_line_ids.mapped('amount'))
            profit = est.amount_untaxed - est.budget_total if est.budget_line_ids else 0.0
            est.budget_profit = profit
            est.budget_profit_pct = profit / est.amount_untaxed if est.amount_untaxed else 0.0

    @api.onchange('business_unit_id')
    def _onchange_business_unit(self):
        if self.business_unit_id:
            self.approved_by = self.business_unit_id.manager_name
            self.approved_title = self.business_unit_id.manager_title

    @api.onchange('lead_id')
    def _onchange_lead(self):
        if self.lead_id:
            vals = self.lead_id._estimation_values()
            vals.pop('is_demo')
            self.update({key: value for key, value in vals.items() if value})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            sheet = self.env['enquiry.sheet'].browse(vals.get('enquiry_sheet_id'))
            unit = self.env['enquiry.business.unit'].browse(vals.get('business_unit_id'))
            if vals.get('name', 'New') == 'New':
                number = self.env['ir.sequence'].sudo().next_by_code('enquiry.quotation.number')
                vals['name'] = 'QT/%s/%s/%s' % (
                    sheet.ref_code or 'OPS', fields.Date.context_today(self).strftime('%y'), number)
            if unit and not vals.get('approved_by'):
                vals.update(approved_by=unit.manager_name, approved_title=unit.manager_title)
        records = super().create(vals_list)
        records._ensure_rates()
        return records

    def _ensure_rates(self):
        for est in self.filtered(lambda e: e.estimation_type == 'door' and not e.rate_id):
            standard = self.env['enquiry.door.rate']._standard(est.company_id)
            if not standard:
                raise UserError('Set up the standard door rates first (Setup > Standard Door Rates).')
            est.rate_id = standard.copy({'name': 'Rates of %s' % est.display_name, 'company_id': est.company_id.id})

    def _check_open(self):
        for est in self:
            if est.state not in OPEN_STATES and not self.env.context.get('estimation_unlock'):
                raise UserError('%s is approved. Use Create Revision to change it.' % est.display_name)

    def write(self, vals):
        if LOCKED_FIELDS & set(vals):
            self._check_open()
        result = super().write(vals)
        if vals.get('estimation_type') == 'door':
            self._ensure_rates()
        return result

    def unlink(self):
        if any(est.state in ('approved', 'quoted') and not est.is_demo for est in self):
            raise UserError('An approved estimation cannot be deleted. Cancel it instead.')
        rates = self.rate_id.filtered(lambda rate: not rate.is_standard)
        result = super().unlink()
        rates.filtered(lambda rate: not rate.estimation_ids).unlink()
        return result

    def _form_action(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Estimation', 'res_model': 'enquiry.estimation',
                'res_id': self.id, 'views': [(False, 'form')]}

    # ------------------------------------------------------------------ process
    def action_fill_budget(self):
        """Budget sheet from the estimated cost. The amounts stay editable."""
        self._check_open()
        for est in self:
            amounts = dict.fromkeys([key for key, _label in BUDGET_LINES], 0.0)
            calculated = ('material', 'manpower', 'transport', 'other')
            if est.estimation_type == 'door':
                rate = est.rate_id._values()
                for line in est.door_line_ids:
                    calc = line._calc(rate)
                    amounts['material'] += (
                        calc['AF'] + calc['AL'] + calc['AN'] + calc['AO'] + calc['AW']) * line.qty
                    amounts['manpower'] += (calc['AM'] + calc['AU']) * line.qty
                    amounts['transport'] += rate['delivery'] * line.qty
            else:
                amounts.update(material=est.material_total, manpower=est.labour_total, other=est.overhead_total)
            old = {line.key: line for line in est.budget_line_ids if line.key}
            new = []
            for pos, (key, label) in enumerate(BUDGET_LINES):
                if key not in old:
                    new.append({'estimation_id': est.id, 'sequence': pos, 'key': key, 'name': label,
                                'amount': round(amounts[key], 2)})
                elif key in calculated:
                    old[key].amount = round(amounts[key], 2)
            self.env['enquiry.estimation.budget'].create(new)

    def action_submit(self):
        for est in self.filtered(lambda e: e.state == 'draft'):
            if not est.amount_untaxed:
                raise UserError('Add the estimation lines first.')
            if est.check_count:
                bad = est.door_line_ids.filtered(lambda line: line.check != 'OK')[0]
                raise UserError('Door %s: %s' % (bad.door_ref or bad.id, bad.check))
            if not est.budget_line_ids:
                est.action_fill_budget()
            est.state = 'submitted'
            est.lead_id._set_enquiry_stage('crm_enquiry_saaskul.stage_budget', 'Pending Quotation')

    def action_dm_approve(self):
        for est in self.filtered(lambda e: e.state == 'submitted'):
            manager = est.business_unit_id.manager_user_id
            if manager and manager != self.env.user and not self.env.user.has_group('base.group_system'):
                raise UserError('Only %s can give the Division Manager approval.' % manager.name)
            est.write({'state': 'dm_approved', 'dm_approver_id': self.env.user.id,
                       'dm_approval_date': fields.Datetime.now()})

    def action_management_approve(self):
        if not self.env.user.has_group('crm_enquiry_saaskul.group_management_approval'):
            raise UserError('You do not have the Management Approval right.')
        self.filtered(lambda e: e.state == 'dm_approved').write({
            'state': 'approved', 'management_approver_id': self.env.user.id,
            'management_approval_date': fields.Datetime.now()})

    def action_reject(self):
        self.filtered(lambda e: e.state in ('submitted', 'dm_approved')).write({
            'state': 'draft', 'dm_approver_id': False, 'dm_approval_date': False})

    def action_cancel(self):
        if any(order.state in ('sale', 'done') for order in self.order_ids):
            raise UserError('The quotation is already a confirmed sales order.')
        self._cancel_open_orders()
        self.write({'state': 'cancel'})

    def _cancel_open_orders(self):
        for order in self.order_ids.filtered(lambda o: o.state in ('draft', 'sent')):
            order._action_cancel()

    def action_create_quotation(self):
        self.ensure_one()
        if self.state != 'approved':
            raise UserError('The budget sheet needs both approvals before the quotation.')
        order = self.env['sale.order'].with_company(self.company_id).create(self._order_values())
        self.state = 'quoted'
        if self.lead_id:
            self.lead_id.write({
                'quotation_ref': self.display_name, 'quotation_date': fields.Date.context_today(self),
                'expected_revenue': self.amount_untaxed})
            self.lead_id._set_enquiry_stage('crm.stage_lead3', 'Quotation sent')
        return {'type': 'ir.actions.act_window', 'name': 'Quotation', 'res_model': 'sale.order',
                'res_id': order.id, 'views': [(False, 'form')]}

    def _order_values(self):
        self.ensure_one()
        tax = self._sale_tax()
        if self.estimation_type == 'door':
            product = self.env.ref('crm_enquiry_saaskul.product_door_set')
            lines = [{'name': line._quotation_text(), 'product_uom_qty': line.qty, 'price_unit': line.unit_price}
                     for line in self.door_line_ids]
        else:
            product = self.env.ref('crm_enquiry_saaskul.product_scope')
            lines = [{'name': line.name, 'product_uom_qty': line.qty, 'price_unit': line.sale_price,
                      'product_id': line.product_id.id or product.id} for line in self.product_line_ids]
            rest = self.amount_untaxed - sum(self.product_line_ids.mapped('sale_total'))
            if self.cost_line_ids or not lines:
                qty = self.quote_qty or 1.0
                lines.append({'name': '%s\n%s' % (self.scope or 'Scope of work', self.project_name or ''),
                              'product_uom_qty': qty, 'price_unit': rest / qty})
        for vals in lines:
            vals.setdefault('product_id', product.id)
            vals.update(tax_id=[(6, 0, tax.ids)])
        return {
            'partner_id': self.partner_id.id, 'company_id': self.company_id.id, 'estimation_id': self.id,
            'opportunity_id': self.lead_id.id, 'business_unit_id': self.business_unit_id.id,
            'origin': self.display_name, 'client_order_ref': self.lead_id.lpo_ref, 'is_demo': self.is_demo,
            'order_line': [_new(vals) for vals in lines],
        }

    def _sale_tax(self):
        """The company's sales VAT at this estimation's rate."""
        taxes = self.env['account.tax'].sudo().search([
            ('company_id', '=', self.company_id.id), ('type_tax_use', '=', 'sale'), ('amount_type', '=', 'percent'),
        ]).filtered(lambda tax: abs(tax.amount - self.vat_rate * 100) < 0.001)
        default = self.company_id.sudo().account_sale_tax_id
        return default if default in taxes else taxes[:1]

    def action_revise(self):
        """R0 -> R1. The old revision is kept for reference."""
        self.ensure_one()
        if any(order.state in ('sale', 'done') for order in self.order_ids):
            raise UserError('The quotation is already a confirmed sales order.')
        revisions = self.search([('name', '=', self.name), ('company_id', '=', self.company_id.id)]).mapped('revision')
        vals = {'name': self.name, 'revision': max(revisions) + 1, 'origin_id': self.id,
                'date': fields.Date.context_today(self)}
        if self.rate_id:
            vals['rate_id'] = self.rate_id.copy({'name': 'Rates of %s R%s' % (self.name, vals['revision'])}).id
        new = self.copy(vals)
        self._cancel_open_orders()
        self.state = 'superseded'
        new.lead_id._set_enquiry_stage('crm.stage_lead2', 'to be revised')
        return new._form_action()

    def action_open_orders(self):
        self.ensure_one()
        action = {'type': 'ir.actions.act_window', 'name': 'Quotations', 'res_model': 'sale.order',
                  'views': [(False, 'tree'), (False, 'form')], 'domain': [('estimation_id', '=', self.id)]}
        if len(self.order_ids) == 1:
            action.update(views=[(False, 'form')], res_id=self.order_ids.id)
        return action

    def action_open_rates(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Rates & Hardware', 'res_model': 'enquiry.door.rate',
                'res_id': self.rate_id.id, 'views': [(False, 'form')]}

    def action_download(self):
        """Context key tab: one tab of the workbook, or the full set when it is empty."""
        self.ensure_one()
        url = '/crm_enquiry_saaskul/estimation/%s.xlsx' % self.id
        if self.env.context.get('tab'):
            url += '?tab=%s' % self.env.context['tab']
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'self'}

    # ------------------------------------------------------------------ print helpers
    def _spec_range(self, field):
        values = [line[field] for line in self.door_line_ids if line[field]]
        if not values:
            return '-'
        low, high = min(values), max(values)
        return '%g mm' % low if low == high else '%g – %g mm' % (low, high)

    def _spec_infill(self):
        used = set(self.door_line_ids.mapped('infill'))
        return ', '.join(name for name in ('Honeycomb', 'Rockwool', 'Polyurethane') if name in used) or '-'

    def _quotation_scope(self):
        installed = self.estimation_type == 'door' and self.price_basis == 'install'
        return '%s%s.' % (self.scope or '', ' and installation' if installed else '')

    def _price_basis_label(self):
        return dict(self._fields['price_basis'].selection)[self.price_basis]


class EstimationDoor(models.Model):
    _name = 'enquiry.estimation.door'
    _description = 'Door Schedule Line'
    _order = 'sequence, id'
    _rec_name = 'door_ref'

    estimation_id = fields.Many2one('enquiry.estimation', required=True, ondelete='cascade', index=True)
    rate_id = fields.Many2one(related='estimation_id.rate_id')
    currency_id = fields.Many2one(related='estimation_id.currency_id')
    sequence = fields.Integer(default=10)
    door_ref = fields.Char('Door Ref')
    location = fields.Char('Location / Level')
    qty = fields.Float('Qty', default=1, digits=(16, 0))
    width = fields.Float('Width (mm)', digits=(16, 0), default=1000)
    height = fields.Float('Height (mm)', digits=(16, 0), default=2200)
    leaves = fields.Selection([('1', '1'), ('2', '2')], default='1', required=True)
    frame_type = fields.Char(default='SRSA')
    jamb = fields.Float('Jamb (mm)', digits=(16, 0), default=150)
    frame_thk = fields.Float('Frame Thk', digits=(16, 2), default=1.5)
    leaf_thk = fields.Float('Leaf Thk', digits=(16, 2), default=1.2)
    infill = fields.Selection([(i, i) for i in ('Honeycomb', 'Rockwool', 'Polyurethane')], default='Honeycomb')
    fire = fields.Char(default='-')
    stc = fields.Char(default='-')
    vision = fields.Char(default='-')
    hs_ref = fields.Char('HS Ref')
    # the codes above are stored; these dropdowns show the choices of this estimation's own price book
    frame_type_id = fields.Many2one(
        'enquiry.door.rate.option', 'Frame', compute='_compute_options', inverse='_inverse_frame',
        domain="[('rate_id', '=', rate_id), ('kind', '=', 'frame')]")
    fire_id = fields.Many2one(
        'enquiry.door.rate.option', 'Fire Rating', compute='_compute_options', inverse='_inverse_fire',
        domain="[('rate_id', '=', rate_id), ('kind', '=', 'fire')]")
    stc_id = fields.Many2one(
        'enquiry.door.rate.option', 'STC', compute='_compute_options', inverse='_inverse_stc',
        domain="[('rate_id', '=', rate_id), ('kind', '=', 'stc')]")
    vision_id = fields.Many2one(
        'enquiry.door.rate.option', 'Vision Panel', compute='_compute_options', inverse='_inverse_vision',
        domain="[('rate_id', '=', rate_id), ('kind', '=', 'vision')]")
    hs_id = fields.Many2one(
        'enquiry.door.hardware.set', 'Hardware', compute='_compute_options', inverse='_inverse_hs',
        domain="[('rate_id', '=', rate_id)]")
    extras = fields.Float('Extras / door')
    remarks = fields.Char()
    door_price = fields.Monetary('Door & Frame', compute='_compute_price', store=True)
    hardware_price = fields.Monetary('Hardware Price', compute='_compute_price', store=True)
    unit_price = fields.Monetary(compute='_compute_price', store=True)
    total = fields.Monetary(compute='_compute_price', store=True)
    cost_total = fields.Monetary('Cost', compute='_compute_price', store=True)
    check = fields.Char(compute='_compute_price', store=True)

    @api.constrains('width', 'height', 'qty')
    def _check_size(self):
        for line in self:
            if line.width <= 100 or line.height <= 100:
                raise ValidationError('Door %s: enter the width and height in millimetres.' % (line.door_ref or ''))
            if line.qty < 0:
                raise ValidationError('Door %s: the quantity cannot be negative.' % (line.door_ref or ''))

    @api.depends('rate_id', 'frame_type', 'fire', 'stc', 'vision', 'hs_ref')
    def _compute_options(self):
        index = {}
        for line in self:
            rate = line.rate_id
            if rate.id not in index:
                index[rate.id] = (
                    {(o.kind, o.code): o.id for o in rate.option_ids}, {s.code: s.id for s in rate.hardware_set_ids})
            options, sets = index[rate.id]
            line.frame_type_id = options.get(('frame', line.frame_type), False)
            line.fire_id = options.get(('fire', line.fire), False)
            line.stc_id = options.get(('stc', line.stc), False)
            line.vision_id = options.get(('vision', line.vision), False)
            line.hs_id = sets.get(line.hs_ref, False)

    def _inverse_frame(self):
        for line in self:
            line.frame_type = line.frame_type_id.code

    def _inverse_fire(self):
        for line in self:
            line.fire = line.fire_id.code or '-'

    def _inverse_stc(self):
        for line in self:
            line.stc = line.stc_id.code or '-'

    def _inverse_vision(self):
        for line in self:
            line.vision = line.vision_id.code or '-'

    def _inverse_hs(self):
        for line in self:
            line.hs_ref = line.hs_id.code

    @api.onchange('frame_type_id')
    def _onchange_frame(self):
        self._inverse_frame()

    @api.onchange('fire_id')
    def _onchange_fire(self):
        self._inverse_fire()

    @api.onchange('stc_id')
    def _onchange_stc(self):
        self._inverse_stc()

    @api.onchange('vision_id')
    def _onchange_vision(self):
        self._inverse_vision()

    @api.onchange('hs_id')
    def _onchange_hs(self):
        self._inverse_hs()

    def write(self, vals):
        self.estimation_id._check_open()
        return super().write(vals)

    def _door(self):
        self.ensure_one()
        return {
            'width': self.width, 'height': self.height, 'leaves': int(self.leaves or 1), 'qty': self.qty,
            'frame': self.frame_type, 'jamb': self.jamb, 'frame_thk': self.frame_thk, 'leaf_thk': self.leaf_thk,
            'infill': self.infill, 'fire': self.fire, 'stc': self.stc, 'vision': self.vision, 'hs': self.hs_ref,
            'extras': self.extras,
        }

    def _calc(self, rate):
        self.ensure_one()
        return door_cost(self._door(), rate, self.estimation_id.price_basis == 'install')

    @api.depends('width', 'height', 'leaves', 'qty', 'frame_type', 'jamb', 'frame_thk', 'leaf_thk', 'infill', 'fire',
                 'stc', 'vision', 'hs_ref', 'extras', 'estimation_id.price_basis', 'estimation_id.rate_id',
                 'estimation_id.rate_id.option_ids.value', 'estimation_id.rate_id.option_ids.code',
                 'estimation_id.rate_id.hardware_ids.line_cost', 'estimation_id.rate_id.hardware_ids.hs_ref',
                 'estimation_id.rate_id.hardware_set_ids.code',
                 *['estimation_id.rate_id.%s' % name for name in RATE_FIELDS])
    def _compute_price(self):
        cache = {}
        for line in self:
            rate = line.estimation_id.rate_id
            if not rate or line.width <= 100 or line.height <= 100:
                line.door_price = line.hardware_price = line.unit_price = line.total = line.cost_total = 0.0
                line.check = 'Size?' if rate else 'OK'
                continue
            if rate.id not in cache:
                cache[rate.id] = rate._values()
            calc = line._calc(cache[rate.id])
            line.door_price, line.hardware_price = calc['S'], calc['T']
            line.unit_price, line.total, line.check = calc['U'], calc['V'], calc['W']
            line.cost_total = (calc['AP'] + calc['AW'] + calc['AU'] + rate.delivery) * line.qty

    def _quotation_text(self):
        self.ensure_one()
        parts = ['%s: %s leaf steel door %g x %g mm' % (
            self.door_ref or 'Door', 'Single' if self.leaves == '1' else 'Double', self.width, self.height),
            'frame %s' % self.frame_type, '%s infill' % self.infill]
        parts += [value for value in (self.fire, self.stc) if value and value != '-']
        if self.vision and self.vision != '-':
            parts.append('vision panel %s' % self.vision)
        if self.hs_ref:
            parts.append('hardware %s' % self.hs_ref)
        return ', '.join(parts)


class EstimationCost(models.Model):
    _name = 'enquiry.estimation.cost'
    _description = 'Estimation Cost Line'
    _order = 'sequence, id'
    _rec_name = 'description'

    estimation_id = fields.Many2one('enquiry.estimation', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(related='estimation_id.currency_id')
    sequence = fields.Integer(default=10)
    kind = fields.Selection([('material', 'Material'), ('labour', 'Labour'), ('overhead', 'Overhead')],
                            default='material', required=True)
    product_id = fields.Many2one('product.product')
    description = fields.Char(required=True)
    qty = fields.Float('Qty / Hours', default=1.0)
    uom = fields.Char('Unit', default='Nos')
    unit_cost = fields.Float('Unit Cost')
    discount = fields.Float('Discount %')
    subtotal = fields.Monetary(compute='_compute_subtotal', store=True)

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id:
            self.description = self.product_id.display_name
            self.uom = self.product_id.uom_id.name
            self.unit_cost = self.product_id.standard_price or self.product_id.lst_price

    @api.depends('qty', 'unit_cost', 'discount')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.unit_cost * (1 - (line.discount or 0.0) / 100.0)

    def write(self, vals):
        self.estimation_id._check_open()
        return super().write(vals)


class EstimationBudget(models.Model):
    _name = 'enquiry.estimation.budget'
    _description = 'Budget Sheet Line'
    _order = 'sequence, id'

    estimation_id = fields.Many2one('enquiry.estimation', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(related='estimation_id.currency_id')
    sequence = fields.Integer(default=100)
    key = fields.Char(readonly=True)
    name = fields.Char('Expense Description', required=True)
    amount = fields.Monetary('Estimated Budget Amount')
    remarks = fields.Char()

    def write(self, vals):
        self.estimation_id._check_open()
        return super().write(vals)
