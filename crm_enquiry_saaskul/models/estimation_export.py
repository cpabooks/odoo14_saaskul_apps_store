import datetime

from odoo import fields, models


class Estimation(models.Model):
    _inherit = 'enquiry.estimation'

    def _budget_data(self):
        self.ensure_one()

        def approval(label, user, date):
            when = fields.Datetime.context_timestamp(self, date).strftime('%d-%b-%Y %H:%M') if date else ''
            return label, 'Y / %s' % user.name if user else 'N', when

        order = self.order_ids.filtered(lambda o: o.state in ('sale', 'done'))[:1]
        return {
            'header': [
                ('Quotation Ref.', self.display_name, 'Date', self.date.strftime('%d-%b-%Y')),
                ('SO No.', order.name or '', 'Currency', self.currency_id.name),
                ('Customer', self.partner_id.name, 'Project', self.project_name or ''),
                ('Payment Term', self.payment_terms or '', 'Business Unit', self.business_unit_id.display_name or ''),
            ],
            'lines': [(line.name, line.amount, line.remarks) for line in self.budget_line_ids],
            'value': self.amount_untaxed,
            'approvals': [
                approval('Division Manager', self.dm_approver_id, self.dm_approval_date),
                approval('Management', self.management_approver_id, self.management_approval_date)],
        }

    def _door_workbook_data(self):
        self.ensure_one()
        rate, partner = self.rate_id, self.partner_id
        address = ', '.join(filter(None, (partner.street, partner.street2, partner.city, partner.country_id.name)))
        return {
            'currency': self.currency_id.name, 'vat_rate': self.vat_rate, 'rate': rate._values(),
            'options': {
                kind: [(o.code, o.name or None, o.value) for o in rate.option_ids.filtered(lambda x: x.kind == kind)]
                for kind in ('frame', 'stc', 'vision', 'fire')},
            'cover': {
                'D10': self.name, 'D11': datetime.datetime.combine(self.date, datetime.time()),
                'D12': self.revision_label, 'D15': partner.name, 'D16': address, 'D17': self.tel, 'D18': self.email,
                'D19': self.attention, 'D20': partner.vat, 'D21': self.customer_enquiry_ref, 'D24': self.project_name,
                'D25': self.main_contractor, 'D26': self.consultant, 'D27': self.employer, 'D28': self.project_stage,
                'D29': self.opportunity_no, 'D32': self.scope, 'D33': self._price_basis_label(),
                'D34': self.delivery_to, 'D35': self.payment_terms, 'D36': self.validity, 'B51': self.prepared_by,
                'B52': self.prepared_title, 'E51': self.approved_by, 'E52': self.approved_title},
            'quotation': {
                'A17': 'VAT (%g%%)' % (self.vat_rate * 100), 'D21': self.fire_standard or None,
                'D27': self.finish or None, 'D28': self.colour or None, 'D29': self.material_note or None},
            'hardware': [(i.hs_ref, i.description, i.model_code or None, i.brand or None, i.qty, i.unit or None,
                          i.finish or None, i.unit_cost) for i in rate.hardware_ids],
            'sets': [(s.code, s.name) for s in rate.hardware_set_ids],
            'doors': [(d.door_ref or None, d.location or None, d.qty, d.width, d.height, int(d.leaves), d.frame_type,
                       d.jamb, d.frame_thk, d.leaf_thk, d.infill or None, d.fire or '-', d.stc or '-', d.vision or '-',
                       d.hs_ref or None, d.extras or None, d.remarks or None) for d in self.door_line_ids],
            'budget': self._budget_data(),
            'company': self.company_id.name, 'logo': self._bom_logo(),
        }

    def _general_workbook_data(self):
        self.ensure_one()

        def rows(kind):
            return [(line.description, line.qty, line.uom or '', line.unit_cost, line.discount,
                     line.product_id.display_name or '') for line in self.cost_line_ids if line.kind == kind]

        return {
            'ref': self.display_name, 'currency': self.currency_id.name, 'vat_rate': self.vat_rate,
            'overhead_pct': self.overhead_pct, 'margin_pct': self.margin_pct, 'scope': self.scope or '',
            'quote_qty': self.quote_qty, 'quote_uom': self.quote_uom or '',
            'products': [(p.name, p.qty, p.uom or '', p.unit_cost, p.sale_price) for p in self.product_line_ids],
            'has_other': bool(self.cost_line_ids),
            'bom': self._bom_data() if (self.product_line_ids or self.cost_line_ids) else None,
            'info': [
                ('Date', self.date.strftime('%d-%b-%Y')), ('Company Name', self.partner_id.name),
                ('Attention', self.attention), ('Tel / Email', ' / '.join(filter(None, (self.tel, self.email)))),
                ('Project Name', self.project_name), ('Project Location', self.project_location),
                ('Customer Enquiry Ref.', self.customer_enquiry_ref),
                ('Business Unit', self.business_unit_id.display_name)],
            'costs': [('Material', rows('material')), ('Labour', rows('labour')), ('Overhead', rows('overhead'))],
            'terms': [
                ('Delivery To', self.delivery_to), ('Payment Terms', self.payment_terms), ('Validity', self.validity),
                ('Price', self._price_basis_label()), ('Prepared By', self.prepared_by),
                ('Approved By', self.approved_by)],
            'budget': self._budget_data(),
        }
