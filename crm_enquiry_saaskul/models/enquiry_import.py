"""Rows of the enquiry monitoring workbook <-> enquiries. Used by the Excel import, the demo and the download."""
import datetime
import json

from odoo import api, fields, models
from odoo.tools.misc import file_open

from ..tools.enquiry_xlsx import normal_name

TENDER = {'jih': 'Job in Hand', 'tender': 'Tender'}
WON = ('won', 'received po', 'receive po', 'po received')
LOST = ('regret', 'not our scope', 'not in our scope', 'close', 'cancelled', 'not quoted', 'out of scope')
REVIEW = ('revise', 'discussion', 'client response', 'client review', 'follow up', 'pending to submit')
PENDING = ('pending', 'awaiting', 'request customer')


def _new(vals):
    return (0, 0, vals)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    @api.model
    def _import_sheet(self, title):
        """The sheet whose name matches the tab, also when the tab title is longer."""
        wanted = normal_name(title)
        sheets = self.env['enquiry.sheet'].search([])
        exact = sheets.filtered(lambda s: normal_name(s.name) == wanted)
        return exact[:1] or sheets.filtered(lambda s: wanted and (
            wanted.startswith(normal_name(s.name)) or normal_name(s.name).startswith(wanted)))[:1]

    @api.model
    def _import_stage(self, row):
        text = ('%s %s' % (row.get('status') or '', ' '.join(row.get('notes') or []))).lower()

        def has(words):
            return any(word in text for word in words)

        if has(WON):
            xmlid = 'crm.stage_lead4'
        elif has(LOST):
            xmlid = 'crm_enquiry_saaskul.stage_lost'
        elif 'pending quotation' in text or (has(PENDING) and not row.get('quotation_ref')):
            xmlid = 'crm.stage_lead2'
        elif has(REVIEW):
            xmlid = 'crm_enquiry_saaskul.stage_review'
        elif row.get('quotation_ref') or row.get('quotation_date') or row.get('amount') or 'price' in text:
            xmlid = 'crm.stage_lead3'
        else:
            xmlid = 'crm.stage_lead1'
        return self.env.ref(xmlid)

    @api.model
    def _import_partner(self, customer, partners):
        key = normal_name(customer) or customer
        if key not in partners:
            Partner = self.env['res.partner']
            exact = customer
            for char in ('\\', '%', '_'):
                exact = exact.replace(char, '\\' + char)
            partners[key] = Partner.search([('name', '=ilike', exact), ('parent_id', '=', False)], limit=1) or (
                Partner.create({'name': customer, 'is_company': True,
                                'is_enquiry_demo': bool(self.env.context.get('enquiry_demo'))}))
        return partners[key]

    @api.model
    def _import_values(self, sheet, row, partners):
        customer = row.get('customer')
        tender = (row.get('tender') or '').strip().lower()
        remarks = [row.get('remarks'), row.get('remarks2')] + list(row.get('notes') or [])
        if tender and tender not in ('job in hand', 'tender'):
            remarks.append(row['tender'])
        classification = (row.get('classification') or '').strip().upper()
        if classification not in dict(self._fields['classification'].selection):
            classification = False
        return {
            'type': 'opportunity', 'enquiry_sheet_id': sheet.id, 'company_id': sheet.company_id.id,
            'business_unit_id': sheet.business_unit_id.id, 'user_id': False, 'team_id': False,
            'name': row.get('project') or row.get('category') or customer or row.get('enquiry_ref'),
            'project_name': row.get('project'), 'classification': classification,
            'partner_id': self._import_partner(customer, partners).id if customer else False,
            'division_code': row.get('division_code'), 'enquiry_remarks': '\n'.join(filter(None, remarks)),
            'enquiry_ref': row.get('enquiry_ref'),
            'sales_person_id': self.env['enquiry.salesperson']._get_by_name(row.get('sales')).id,
            'project_location': row.get('location'), 'work_category': row.get('category'),
            'contact_name': row.get('contact'), 'phone': row.get('phone'),
            'tender_type': {'job in hand': 'jih', 'tender': 'tender'}.get(tender, False),
            'quotation_ref': row.get('quotation_ref'), 'expected_revenue': row.get('amount') or 0.0,
            'enquiry_status': row.get('status'), 'stage_id': self._import_stage(row).id,
            'receive_date': row.get('receive_date') or False, 'technical_date': row.get('technical_date') or False,
            'enquiry_deadline': row.get('deadline') or False, 'quotation_date': row.get('quotation_date') or False,
        }

    @api.model
    def _import_rows(self, sheet, rows, update=False):
        """Returns (created, updated, skipped). A row is known by its references, customer and project."""
        demo = bool(self.env.context.get('enquiry_demo'))
        Lead = self.sudo().with_context(
            tracking_disable=True, mail_create_nolog=True, mail_create_nosubscribe=True, enquiry_no_ref=True)
        known = {lead.import_key: lead for lead in Lead.with_context(active_test=False).search(
            [('enquiry_sheet_id', '=', sheet.id), ('import_key', '!=', False)])}
        # an enquiry made or quoted in Odoo is found by its reference, when that reference is used only once
        by_ref = {}
        for lead in Lead.with_context(active_test=False).search(
                [('enquiry_sheet_id', '=', sheet.id), ('enquiry_ref', '!=', False)]):
            by_ref.setdefault(normal_name(lead.enquiry_ref), []).append(lead)
        row_refs = [normal_name(row.get('enquiry_ref')) for row in rows]
        partners, seen, new = {}, {}, []
        updated = skipped = 0
        for row in rows:
            key = '|'.join(normal_name(row.get(name)) for name in ('enquiry_ref', 'quotation_ref', 'customer', 'project'))
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                key = '%s#%s' % (key, seen[key])
            lead = known.get(key)
            ref = normal_name(row.get('enquiry_ref'))
            if not lead and ref and row_refs.count(ref) == 1 and len(by_ref.get(ref, [])) == 1:
                lead = by_ref[ref][0]
            if lead and not demo and lead.is_demo:
                lead.is_demo = False  # now part of the real register: Remove Demo must keep it
                lead.partner_id.is_enquiry_demo = False
            if lead and not update:
                skipped += 1
            elif lead:
                lead.write(Lead._import_values(sheet, row, partners))
                updated += 1
            else:
                new.append(dict(Lead._import_values(sheet, row, partners), import_key=key, is_demo=demo))
        Lead.create(new)
        if not demo:
            for partner in partners.values():
                if partner.is_enquiry_demo:
                    partner.is_enquiry_demo = False
        return len(new), updated, skipped

    def _export_row(self):
        self.ensure_one()
        return {
            'classification': self.classification, 'division_code': self.division_code,
            'remarks': self.enquiry_remarks, 'enquiry_ref': self.enquiry_ref, 'sales': self.sales_person_id.name,
            'receive_date': self.receive_date, 'technical_date': self.technical_date, 'deadline': self.enquiry_deadline,
            'customer': self.partner_id.name or self.partner_name or self.email_from, 'project': self.project_name,
            'location': self.project_location, 'category': self.work_category, 'contact': self.contact_name,
            'phone': self.phone, 'tender': TENDER.get(self.tender_type), 'quotation_ref': self.quotation_ref,
            'amount': self.expected_revenue, 'quotation_date': self.quotation_date,
            'status': self.enquiry_status or self.stage_id.name,
        }


class ResPartner(models.Model):
    _inherit = 'res.partner'

    is_enquiry_demo = fields.Boolean(readonly=True, copy=False)


class EnquiryDemo(models.AbstractModel):
    """Sample enquiries with invented names, to try the screens. One button removes them again."""
    _name = 'enquiry.demo'
    _description = 'Enquiry Demo Data'

    @api.model
    def _data(self):
        with file_open('crm_enquiry_saaskul/data/enquiry_demo.json', 'r') as stream:
            data = json.load(stream)
        today = fields.Date.context_today(self)
        for row in data['enquiries']:
            for key, name in (('receive_days', 'receive_date'), ('deadline_days', 'deadline'), ('quotation_days', 'quotation_date')):
                if key in row:
                    row[name] = today - datetime.timedelta(days=row.pop(key))
        return data

    @api.model
    def load(self):
        self = self.sudo().with_context(enquiry_demo=True)
        data, tabs, created = self._data(), {}, 0
        Lead = self.env['crm.lead']
        for row in data['enquiries']:
            tabs.setdefault(row['sheet'], []).append(row)
        for title, rows in tabs.items():
            sheet = Lead._import_sheet(title)
            if sheet:
                created += Lead._import_rows(sheet, rows)[0]
        if created:
            self._load_estimations(data)
            for lead in Lead.search([('is_demo', '=', True), ('stage_id.is_won', '=', True)]):
                if lead.project_name and not lead.enquiry_project_ids:
                    self.env['project.project'].create(lead._project_values())
        return created

    @api.model
    def _load_estimations(self, data):
        """One door quotation and one fabrication estimate with a bill of materials."""
        Lead, Estimation = self.env['crm.lead'], self.env['enquiry.estimation']
        doors, general = data['doors'], data['general']
        lead = Lead.search([('enquiry_ref', '=', doors['enquiry_ref']), ('is_demo', '=', True)], limit=1)
        if lead and not lead.estimation_ids:
            lines = [_new(dict(line, sequence=pos, leaves=str(line['leaves'])))
                     for pos, line in enumerate(doors['lines'], 1)]
            Estimation.create(dict(lead._estimation_values(), lead_id=lead.id,
                                   estimation_type='door', door_line_ids=lines)).action_fill_budget()
        lead = Lead.search([('enquiry_ref', '=', general['enquiry_ref']), ('is_demo', '=', True)], limit=1)
        if lead and not lead.estimation_ids:
            estimation = Estimation.create(dict(lead._estimation_values(), lead_id=lead.id, estimation_type='general'))
            for product in general['products']:
                line = self.env['enquiry.estimation.product'].create({
                    'estimation_id': estimation.id, 'item_code': product['item_code'], 'name': product['name'],
                    'qty': product['qty']})
                self.env['enquiry.estimation.cost'].create([{
                    'product_line_id': line.id, 'sequence': pos, 'kind': kind, 'description': text, 'qty': qty,
                    'uom': uom, 'unit_cost': cost} for pos, (kind, text, qty, uom, cost) in enumerate(product['lines'], 1)])
            estimation.action_fill_budget()

    @api.model
    def remove(self):
        self = self.sudo()
        Lead = self.env['crm.lead'].with_context(active_test=False)
        leads = Lead.search([('is_demo', '=', True)])
        estimations = self.env['enquiry.estimation'].search([('lead_id', 'in', leads.ids)])
        orders = self.env['sale.order'].search(
            ['|', ('opportunity_id', 'in', leads.ids), ('estimation_id', 'in', estimations.ids)])
        invoiced = orders.filtered('invoice_ids')
        leads -= invoiced.opportunity_id | invoiced.estimation_id.lead_id  # billed work is no longer demo
        estimations = estimations.filtered(lambda est: est.lead_id in leads)
        orders -= invoiced
        for order in orders:
            if order.state == 'done':
                order.action_unlock()
            if order.state != 'cancel':
                order._action_cancel()
        projects = self.env['project.project'].with_context(active_test=False).search([('enquiry_id', 'in', leads.ids)])
        self.env['project.task'].with_context(active_test=False).search([('project_id', 'in', projects.ids)]).unlink()
        projects.unlink()
        orders.unlink()
        estimations.with_context(estimation_unlock=True).unlink()
        count, partners = len(leads), leads.partner_id.filtered('is_enquiry_demo')
        leads.unlink()
        for partner in partners:
            if Lead.search_count([('partner_id', '=', partner.id)]):
                continue
            try:
                with self.env.cr.savepoint():
                    partner.unlink()
            except Exception:  # used somewhere else: the customer stays
                partner.is_enquiry_demo = False
        return count
