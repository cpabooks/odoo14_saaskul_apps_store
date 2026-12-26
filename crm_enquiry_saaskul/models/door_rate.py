from odoo import api, fields, models
from odoo.exceptions import UserError

RATE_FIELDS = (
    'gi', 'density', 'powder', 'reinforcement', 'honeycomb', 'honeycomb_area', 'glue', 'rockwool', 'polyurethane',
    'consumables', 'caps_qty', 'caps', 'reinf_frame', 'reinf_leaf', 'powder_leaf', 'powder_frame', 'glue_per_sqm',
    'coil_a', 'coil_b', 'sheet_allowance', 'leaf_bend', 'frame_stop', 'clear_single', 'clear_double',
    'leaf_w_single', 'leaf_w_double', 'leaf_h', 'fire_label', 'delivery', 'method', 'door_overhead', 'door_margin',
    'hw_overhead', 'hw_margin', 'door_divisor', 'hw_divisor', 'frame_addon_lm', 'set_addon', 'uplift',
    'install_single', 'install_double', 'rounding',
)
OPTION_KINDS = [
    ('frame', 'Frame type'), ('infill', 'Leaf infill'), ('stc', 'STC rating'),
    ('vision', 'Vision panel'), ('fire', 'Fire rating'),
]


class DoorRate(models.Model):
    """A price book: material rates, option prices and hardware sets. Every door estimation keeps its own copy,
    so a later change of the standard rates never changes a quotation that was already made."""
    _name = 'enquiry.door.rate'
    _description = 'Door Rates & Hardware'
    _order = 'is_standard desc, id desc'

    name = fields.Char(required=True, default='Standard Rates')
    is_standard = fields.Boolean('Standard Price Book', copy=False)
    company_id = fields.Many2one('res.company')
    note = fields.Text()
    # 1. material rates (MATERIAL LIST)
    gi = fields.Float('GI sheet / coil (per kg)', digits=(16, 4))
    density = fields.Float('Steel density (kg per m2 per mm)', digits=(16, 4), default=7.85)
    powder = fields.Float('Powder coating (per kg)', digits=(16, 4))
    reinforcement = fields.Float('Reinforcement steel (per kg)', digits=(16, 4))
    honeycomb = fields.Float('Honeycomb (per piece)', digits=(16, 4))
    honeycomb_area = fields.Float('Honeycomb area per piece (sqm)', digits=(16, 4), default=2.2)
    glue = fields.Float('PU glue (per kg)', digits=(16, 4))
    rockwool = fields.Float('Rockwool (per sqm)', digits=(16, 4))
    polyurethane = fields.Float('Polyurethane infill (per sqm)', digits=(16, 4))
    consumables = fields.Float('Consumables (per frame and per leaf)', digits=(16, 4))
    caps_qty = fields.Float('End / PVC caps per frame')
    caps = fields.Float('End / PVC cap (each)', digits=(16, 4))
    # 2. fixed quantities
    reinf_frame = fields.Float('Reinforcement per frame (kg)', digits=(16, 4))
    reinf_leaf = fields.Float('Reinforcement per leaf (kg)', digits=(16, 4))
    powder_leaf = fields.Float('Powder per sqm of leaf (kg)', digits=(16, 4))
    powder_frame = fields.Float('Powder per sqm of frame (kg)', digits=(16, 4))
    glue_per_sqm = fields.Float('PU glue per sqm of leaf (kg)', digits=(16, 6), compute='_compute_glue', store=True)
    # 3. coil and geometry
    coil_a = fields.Float('Coil width A (mm)', default=1219)
    coil_b = fields.Float('Coil width B (mm)', default=1500, help='0 when not stocked.')
    sheet_allowance = fields.Float('Sheet length allowance (mm)')
    leaf_bend = fields.Float('Leaf bend / return allowance (mm)', default=156)
    frame_stop = fields.Float('Frame stop deduction per side (mm)', default=51)
    clear_single = fields.Float('Clearances, single leaf (mm)', default=16)
    clear_double = fields.Float('Clearances, double leaf (mm)', default=20)
    leaf_w_single = fields.Float('Leaf width deduction, single (mm)', default=92)
    leaf_w_double = fields.Float('Leaf width deduction, double (mm)', default=96)
    leaf_h = fields.Float('Leaf height deduction (mm)', default=53)
    # 4. labels, delivery
    fire_label = fields.Float('Fire label (frame and each leaf)')
    delivery = fields.Float('Delivery per door set')
    # 5. pricing
    method = fields.Selection([('cost_plus', 'Cost-plus'), ('template', 'Divisor')], default='cost_plus', required=True)
    door_overhead = fields.Float('Door overhead', default=0.10)
    door_margin = fields.Float('Door margin', default=0.30)
    hw_overhead = fields.Float('Hardware overhead', default=0.10)
    hw_margin = fields.Float('Hardware margin', default=0.30)
    door_divisor = fields.Float('Frame / leaf pricing divisor', default=0.40)
    hw_divisor = fields.Float('Hardware pricing divisor', default=0.70)
    frame_addon_lm = fields.Float('Frame add-on per linear metre')
    set_addon = fields.Float('Add-on per door set')
    uplift = fields.Float('Overall uplift', default=1.10)
    install_single = fields.Float('Installation, single leaf')
    install_double = fields.Float('Installation, double leaf')
    rounding = fields.Float('Round unit price up to', default=10)
    option_ids = fields.One2many('enquiry.door.rate.option', 'rate_id', copy=True)
    hardware_set_ids = fields.One2many('enquiry.door.hardware.set', 'rate_id', 'Hardware Sets', copy=True)
    hardware_ids = fields.One2many('enquiry.door.hardware', 'rate_id', 'Hardware Items', copy=True)
    estimation_ids = fields.One2many('enquiry.estimation', 'rate_id')

    @api.depends('honeycomb_area')
    def _compute_glue(self):
        for rate in self:
            rate.glue_per_sqm = 1.0 / rate.honeycomb_area if rate.honeycomb_area else 0.0

    def _values(self):
        self.ensure_one()
        vals = {name: self[name] for name in RATE_FIELDS}
        options = {kind: {} for kind, _label in OPTION_KINDS}
        for option in self.option_ids:
            options[option.kind][option.code] = option.value
        hardware = {line.code: 0.0 for line in self.hardware_set_ids}
        for item in self.hardware_ids:
            hardware[item.hs_ref] = hardware.get(item.hs_ref, 0.0) + item.line_cost
        vals.update(options=options, hardware=hardware)
        return vals

    @api.model
    def _standard(self, company):
        rates = self.search([('is_standard', '=', True), ('company_id', 'in', (company.id, False))])
        return rates.sorted(lambda rate: not rate.company_id)[:1]

    def _check_unlocked(self):
        locked = self.estimation_ids.filtered(lambda est: est.state not in ('draft', 'submitted', 'dm_approved'))
        if locked and not self.env.context.get('estimation_unlock'):
            raise UserError('Estimation %s is approved. Create a revision to change its rates.' % locked[0].name)

    def write(self, vals):
        self._check_unlocked()
        return super().write(vals)

    def action_update_from_standard(self):
        """Bring today's standard prices into this estimation."""
        self.ensure_one()
        self._check_unlocked()
        standard = self._standard(self.company_id or self.env.company)
        if not standard or standard == self:
            raise UserError('No standard price book was found.')
        vals = {name: standard[name] for name in RATE_FIELDS if name != 'glue_per_sqm'}
        copied = standard.copy_data()[0]
        for name in ('option_ids', 'hardware_set_ids', 'hardware_ids'):
            self[name].unlink()
            vals[name] = copied[name]
        self.write(vals)


class DoorRateLine(models.AbstractModel):
    """Options, hardware sets and items follow the lock of their price book."""
    _name = 'enquiry.door.rate.line'
    _description = 'Door Price Book Line'

    rate_id = fields.Many2one('enquiry.door.rate', required=True, ondelete='cascade', index=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.rate_id._check_unlocked()
        return records

    def write(self, vals):
        self.rate_id._check_unlocked()
        return super().write(vals)

    def unlink(self):
        self.rate_id._check_unlocked()
        return super().unlink()


class DoorRateOption(models.Model):
    _name = 'enquiry.door.rate.option'
    _inherit = 'enquiry.door.rate.line'
    _description = 'Door Option Price'
    _order = 'kind, sequence, id'

    sequence = fields.Integer(default=10)
    kind = fields.Selection(OPTION_KINDS, required=True)
    code = fields.Char(required=True)
    name = fields.Char('Description')
    value = fields.Float(help='Frame: profile in mm without the jamb. Infill: labour per leaf. STC: cost per door set. '
                              'Vision panel: selling price per leaf. Fire: extra selling price per door set.')

    _sql_constraints = [('code_uniq', 'unique(rate_id, kind, code)', 'This option is already in the price book.')]

    def name_get(self):
        # the frame list shows the meaning of the code, the other codes speak for themselves
        return [(option.id, '%s - %s' % (option.code, option.name) if option.kind == 'frame' and option.name
                 else option.code) for option in self]

    @api.model
    def _name_search(self, name='', args=None, operator='ilike', limit=100, name_get_uid=None):
        domain = ['|', ('code', operator, name), ('name', operator, name)] if name else []
        return self._search(domain + (args or []), limit=limit, access_rights_uid=name_get_uid)


class DoorHardwareSet(models.Model):
    _name = 'enquiry.door.hardware.set'
    _inherit = 'enquiry.door.rate.line'
    _description = 'Door Hardware Set'
    _order = 'rate_id, sequence, id'
    _rec_name = 'code'

    sequence = fields.Integer(default=10)
    code = fields.Char('HS Ref', required=True)
    name = fields.Char('Description')
    cost = fields.Float('Cost / door set', compute='_compute_cost')
    price = fields.Float('Price / door set', compute='_compute_cost')

    @api.depends('code', 'rate_id.hardware_ids.hs_ref', 'rate_id.hardware_ids.qty', 'rate_id.hardware_ids.unit_cost',
                 'rate_id.method', 'rate_id.hw_overhead', 'rate_id.hw_margin', 'rate_id.hw_divisor')
    def _compute_cost(self):
        for line in self:
            rate = line.rate_id
            line.cost = sum(rate.hardware_ids.filtered(lambda item: item.hs_ref == line.code).mapped('line_cost'))
            if rate.method == 'template':
                line.price = line.cost / (rate.hw_divisor or 1.0)
            else:
                line.price = line.cost * (1 + rate.hw_overhead + rate.hw_margin)


class DoorHardware(models.Model):
    _name = 'enquiry.door.hardware'
    _inherit = 'enquiry.door.rate.line'
    _description = 'Door Hardware Item'
    _order = 'rate_id, sequence, id'
    _rec_name = 'description'

    sequence = fields.Integer(default=10)
    hs_ref = fields.Char('HS Ref', required=True)
    description = fields.Text(required=True)
    model_code = fields.Char('Model / Code')
    brand = fields.Char()
    qty = fields.Float('Qty per door set', default=1)
    unit = fields.Char(default='Each')
    finish = fields.Char()
    unit_cost = fields.Float('Unit cost')
    line_cost = fields.Float('Line cost', compute='_compute_line_cost', store=True)

    @api.depends('qty', 'unit_cost')
    def _compute_line_cost(self):
        for item in self:
            item.line_cost = item.qty * item.unit_cost
