"""Final products of an estimation, each costed with its own bill of materials
(materials and labour for one unit, overhead on top), and the BOM of the whole estimation."""
import base64

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..tools.door_calc import round_up

KINDS = ('material', 'labour', 'overhead')


def _new(vals):
    return (0, 0, vals)


class EstimationProduct(models.Model):
    _name = 'enquiry.estimation.product'
    _description = 'Final Product (BOM Costing)'
    _order = 'sequence, id'

    estimation_id = fields.Many2one('enquiry.estimation', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='estimation_id.company_id')
    currency_id = fields.Many2one(related='estimation_id.currency_id')
    sequence = fields.Integer(default=10)
    item_code = fields.Char('Item Code')
    name = fields.Char('Final Product', required=True)
    product_id = fields.Many2one('product.product', 'Product', help='The product this costing belongs to. '
                                 'Choosing a product that was costed before brings its materials and labour.')
    qty = fields.Float('Qty', default=1.0, digits=(16, 2))
    uom = fields.Char('Unit', default='Nos')
    overhead_pct = fields.Float('Overhead %', default=0.30, digits=(16, 4),
                                help='On the material and labour cost of one unit.')
    line_ids = fields.One2many('enquiry.estimation.cost', 'product_line_id', 'Materials & Labour', copy=True)
    remarks = fields.Char()
    material_cost = fields.Monetary('Material / Unit', compute='_compute_cost', store=True)
    labour_cost = fields.Monetary('Labour / Unit', compute='_compute_cost', store=True)
    overhead_cost = fields.Monetary('Overhead / Unit', compute='_compute_cost', store=True)
    unit_cost = fields.Monetary('Cost / Unit', compute='_compute_cost', store=True)
    total_cost = fields.Monetary('Total Cost', compute='_compute_cost', store=True)
    sale_price = fields.Monetary('Selling Price / Unit', compute='_compute_cost', store=True)
    sale_total = fields.Monetary('Selling Total', compute='_compute_cost', store=True)

    @api.depends('qty', 'overhead_pct', 'line_ids.subtotal', 'line_ids.kind', 'estimation_id.margin_pct')
    def _compute_cost(self):
        for product in self:
            cost = dict.fromkeys(KINDS, 0.0)
            for line in product.line_ids:
                cost[line.kind or 'material'] += line.subtotal
            overhead = cost['overhead'] + (cost['material'] + cost['labour']) * product.overhead_pct
            unit = cost['material'] + cost['labour'] + overhead
            price = round_up(unit * (1 + product.estimation_id.margin_pct)) if unit else 0.0
            product.update({
                'material_cost': cost['material'], 'labour_cost': cost['labour'], 'overhead_cost': overhead,
                'unit_cost': unit, 'total_cost': unit * product.qty,
                'sale_price': price, 'sale_total': price * product.qty})

    @api.onchange('product_id')
    def _onchange_product(self):
        product = self.product_id
        if not product:
            return
        if not self.name:
            self.name = product.name
        if not self.item_code:
            self.item_code = product.default_code
        if not self.line_ids:
            last = self.search([('product_id', '=', product.id), ('line_ids', '!=', False),
                                ('id', 'not in', self.ids or [0])], order='id desc', limit=1)
            if last:
                self.overhead_pct = last.overhead_pct
                self.line_ids = [_new(line._copy_values()) for line in last.line_ids]

    def write(self, vals):
        self.estimation_id._check_open()
        return super().write(vals)

    def action_save_product(self):
        """The final product becomes (or updates) a product: its cost is the cost of one unit."""
        for line in self:
            vals = {'standard_price': line.unit_cost}
            if line.item_code:
                vals['default_code'] = line.item_code
            if line.product_id:
                line.product_id.write(vals)
            else:
                vals.update(name=line.name, type='consu', sale_ok=True, purchase_ok=False,
                            list_price=line.sale_price, company_id=False)
                line.with_context(estimation_unlock=True).product_id = self.env['product.product'].create(vals)
        return True

    def _door_name(self, door, pos):
        rating = door.fire if door.fire and door.fire != '-' else 'Non-rated'
        return 'Door Type %s - %s leaf, %s, %s infill - (%gX%gX%g) - %g Nos' % (
            door.door_ref or 'D-%02d' % pos, 'Single' if door.leaves == '1' else 'Double', rating, door.infill or '-',
            door.width, door.height, door.jamb, door.qty)


class EstimationCost(models.Model):
    _inherit = 'enquiry.estimation.cost'

    product_line_id = fields.Many2one('enquiry.estimation.product', 'Final Product', ondelete='cascade', index=True)
    total_qty = fields.Float('Total Qty', compute='_compute_total_qty', digits=(16, 2),
                             help='Quantity for one unit x quantity of the final product.')

    @api.depends('qty', 'product_line_id.qty')
    def _compute_total_qty(self):
        for line in self:
            line.total_qty = line.qty * (line.product_line_id.qty if line.product_line_id else 1.0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('product_line_id'):
                vals['estimation_id'] = self.env['enquiry.estimation.product'].browse(
                    vals['product_line_id']).estimation_id.id
        return super().create(vals_list)

    def _copy_values(self):
        self.ensure_one()
        return {'sequence': self.sequence, 'kind': self.kind, 'product_id': self.product_id.id,
                'description': self.description, 'qty': self.qty, 'uom': self.uom,
                'unit_cost': self.unit_cost, 'discount': self.discount}

    def _net_unit_cost(self):
        return self.unit_cost * (1 - (self.discount or 0.0) / 100.0)


class Estimation(models.Model):
    _inherit = 'enquiry.estimation'

    product_line_ids = fields.One2many('enquiry.estimation.product', 'estimation_id', 'Final Products', copy=True)
    product_count = fields.Integer(compute='_compute_product_count')
    bom_html = fields.Html('BOM', compute='_compute_bom_html', sanitize=False)

    @api.depends('product_line_ids')
    def _compute_product_count(self):
        for est in self:
            est.product_count = len(est.product_line_ids)

    # ------------------------------------------------------------------ BOM data, used by the form, Excel and PDF
    def _bom_ref(self):
        return self.name.replace('QT/', 'BOM-').replace('/', '-')

    def _bom_logo(self):
        # the form reads with bin_size: the logo is read again as its content
        logo = self.company_id.sudo().with_context(bin_size=False).logo
        return base64.b64decode(logo) if logo else None

    def _bom_blocks(self):
        """One block per final product; costs that belong to no final product make one more block."""
        self.ensure_one()
        blocks = [{
            'code': product.item_code or '', 'name': product.name, 'qty': product.qty, 'uom': product.uom or '',
            'overhead_pct': product.overhead_pct, 'lines': product.line_ids, 'remarks': product.remarks or '',
            'material': product.material_cost, 'labour': product.labour_cost, 'overhead': product.overhead_cost,
            'unit_cost': product.unit_cost, 'total_cost': product.total_cost,
        } for product in self.product_line_ids]
        if self.cost_line_ids:
            cost = dict.fromkeys(KINDS, 0.0)
            for line in self.cost_line_ids:
                cost[line.kind or 'material'] += line.subtotal
            # as before final products: the overhead % of these lines is priced like the margin, not a cost
            overhead = cost['overhead']
            unit = cost['material'] + cost['labour'] + overhead
            blocks.append({
                'code': '', 'name': self.scope or 'Other costs', 'qty': 1.0, 'uom': self.quote_uom or 'Lot',
                'overhead_pct': 0.0, 'lines': self.cost_line_ids, 'remarks': '',
                'material': cost['material'], 'labour': cost['labour'], 'overhead': overhead,
                'unit_cost': unit, 'total_cost': unit})
        return blocks

    def _bom_data(self, logo=True):
        self.ensure_one()
        blocks = self._bom_blocks()
        groups = {kind: {} for kind in KINDS}
        details = []
        for block in blocks:
            rows = []
            for kind in KINDS:
                for line in block['lines'].filtered(lambda x, k=kind: (x.kind or 'material') == k):
                    unit_price = line._net_unit_cost()
                    rows.append({'kind': kind, 'code': line.product_id.default_code or '',
                                 'description': line.description, 'qty': line.qty, 'uom': line.uom or '',
                                 'price': unit_price, 'total': line.qty * unit_price,
                                 'total_qty': line.qty * block['qty']})
                    key = (line.product_id.id or (line.description or '').strip().lower(), line.uom or '',
                           round(unit_price, 4))
                    group = groups[kind].setdefault(key, {
                        'code': line.product_id.default_code or '', 'description': line.description,
                        'uom': line.uom or '', 'price': unit_price, 'qty': 0.0})
                    group['qty'] += line.qty * block['qty']
            details.append(dict(block, rows=rows))
        order = self.order_ids.filtered(lambda o: o.state in ('sale', 'done'))[:1]
        logo = self._bom_logo() if logo else None
        return {
            'currency': self.currency_id.name,
            'company': self.company_id.name,
            'logo': logo,
            'logo_src': 'data:image/png;base64,%s' % base64.b64encode(logo).decode() if logo else '',
            'date': self.date,
            'form': ('BILL OF MATERIALS', self.revision_label, self.date.strftime('%d.%m.%Y')),
            'client': self.partner_id.name or '', 'project': self.project_name or '',
            'ref': self._bom_ref(), 'revision': self.revision_label,
            'lpo': self.lead_id.lpo_ref or order.client_order_ref or '', 'so': order.name or '',
            'components': list(groups['material'].values()),
            'labour': list(groups['labour'].values()),
            'overheads': list(groups['overhead'].values()),
            'details': details,
            'margin_pct': self.margin_pct,
            'selling': self.amount_untaxed,
            'prepared_by': self.prepared_by or '',
            'quotation_ref': self.display_name,
        }

    @api.depends('product_line_ids.total_cost', 'product_line_ids.line_ids.subtotal', 'cost_line_ids.subtotal',
                 'amount_untaxed', 'margin_pct')
    def _compute_bom_html(self):
        for est in self:
            if est.estimation_type != 'general' or not (est.product_line_ids or est.cost_line_ids):
                est.bom_html = False
                continue
            data = est._bom_data(logo=False)

            def money(value):
                return '{:,.2f}'.format(value or 0.0)

            def table(title, head, rows, total_label, total):
                cells = ''.join('<th>%s</th>' % escape(h) for h in head)
                body = ''.join('<tr>%s</tr>' % ''.join(
                    '<td class="%s">%s</td>' % ('text-end' if pos >= len(row) - 3 else '', escape(value))
                    for pos, value in enumerate(row)) for row in rows)
                foot = '<tr class="fw-bold"><td colspan="%d" class="text-end">%s</td><td class="text-end">%s</td></tr>' % (
                    len(head) - 1, escape(total_label), money(total))
                return ('<h6 class="mt-3 mb-1">%s</h6><table class="table table-sm table-bordered o_bom_table">'
                        '<thead><tr>%s</tr></thead><tbody>%s%s</tbody></table>') % (escape(title), cells, body, foot)

            cur = data['currency']
            html = ''
            for title, key in (('1. Components', 'components'), ('2. Labour', 'labour')):
                rows = [(pos, c['description'], c['uom'], '{:,.2f}'.format(c['qty']), money(c['price']),
                         money(c['qty'] * c['price'])) for pos, c in enumerate(data[key], 1)]
                if rows:
                    html += table(title, ('SI.NO', 'Description', 'Unit', 'Total Qty', 'Unit Price (%s)' % cur,
                                          'Total Cost (%s)' % cur), rows, 'Total',
                                  sum(c['qty'] * c['price'] for c in data[key]))
            rows = [(pos, d['name'], d['uom'], '{:,.2f}'.format(d['qty']), money(d['unit_cost']), money(d['total_cost']))
                    for pos, d in enumerate(data['details'], 1)]
            html += table('3. List of Final Products', ('SI.NO', 'Description', 'Unit', 'Qty', 'Cost / Unit (%s)' % cur,
                                                        'Total Cost (%s)' % cur), rows, 'Total Budget Value (Cost)',
                          sum(d['total_cost'] for d in data['details']))
            est.bom_html = Markup(html)

    def action_import_door_types(self):
        """Final products named from the door schedule of the door calculator of the same enquiry."""
        self.ensure_one()
        self._check_open()
        domain = [('estimation_type', '=', 'door'), ('state', 'not in', ('superseded', 'cancel')),
                  ('id', '!=', self.id)]
        if self.lead_id:
            domain.append(('lead_id', '=', self.lead_id.id))
        else:
            domain += [('partner_id', '=', self.partner_id.id), ('project_name', '=', self.project_name)]
        source = self.search(domain, order='revision desc, id desc', limit=1)
        if not source.door_line_ids:
            raise UserError('No door calculator with a door schedule was found for %s.' % (
                self.lead_id.display_name or self.partner_id.display_name))
        Product = self.env['enquiry.estimation.product']
        have = set(self.product_line_ids.mapped('name'))
        start = max(self.product_line_ids.mapped('sequence'), default=0)
        vals = []
        for pos, door in enumerate(source.door_line_ids, 1):
            name = Product._door_name(door, pos)
            if name not in have:
                vals.append({'estimation_id': self.id, 'sequence': start + pos, 'item_code': door.door_ref or False,
                             'name': name, 'qty': door.qty, 'uom': 'Nos'})
        if not vals:
            raise UserError('The door types of %s are already here.' % source.display_name)
        Product.create(vals)
        return True

    def action_print_bom(self):
        self.ensure_one()
        if not (self.product_line_ids or self.cost_line_ids):
            raise UserError('Add the final products first.')
        # these reports have their own header: the company document layout is not asked for
        return self.env.ref('crm_enquiry_saaskul.report_bom_action').report_action(self, config=False)

    def action_print_quotation(self):
        self.ensure_one()
        return self.env.ref('crm_enquiry_saaskul.report_quotation_action').report_action(self, config=False)
