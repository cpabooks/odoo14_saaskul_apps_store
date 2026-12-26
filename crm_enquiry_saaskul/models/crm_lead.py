import re

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext

CLASSIFICATIONS = [(c, c) for c in ('A', 'B', 'C', 'D', 'N', 'S')]


def _new(vals):
    return (0, 0, vals)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    business_unit_id = fields.Many2one('enquiry.business.unit', 'Business Unit', index=True, tracking=True,
                                       domain="[('company_id', '=', company_id)]")
    enquiry_sheet_id = fields.Many2one('enquiry.sheet', 'Enquiry Sheet', index=True)
    classification = fields.Selection(CLASSIFICATIONS)
    enquiry_ref = fields.Char('Enquiry Ref.', copy=False, index=True)
    sales_person_id = fields.Many2one('enquiry.salesperson', 'Sales')
    receive_date = fields.Date('Inq. Rcv. Date', default=fields.Date.context_today, index=True)
    technical_date = fields.Date('Sent to Technical')
    enquiry_deadline = fields.Date('Submission Deadline', tracking=True)
    project_name = fields.Char('Project')
    project_location = fields.Char('Project Location')
    work_category = fields.Char('Category')
    tender_type = fields.Selection([('jih', 'Job in Hand'), ('tender', 'Tender')], 'Tender / JIH')
    quotation_ref = fields.Char('Quo. Ref', copy=False)
    quotation_date = fields.Date('Quotation Date', copy=False)
    enquiry_status = fields.Char('Status', tracking=True)
    enquiry_remarks = fields.Text('Remarks')
    consultant_id = fields.Many2one('res.partner', 'Consultant')
    main_contractor_id = fields.Many2one('res.partner', 'Main Contractor')
    end_client_id = fields.Many2one('res.partner', 'Client / Employer')
    loi_date = fields.Date('LOI Date')
    lpo_ref = fields.Char('LPO No.')
    lpo_date = fields.Date('LPO Date')
    from_email = fields.Boolean('Created from Email', readonly=True, copy=False)
    is_demo = fields.Boolean(readonly=True, copy=False, index=True)
    import_key = fields.Char(readonly=True, copy=False, index=True)
    division_code = fields.Char()
    enquiry_email_count = fields.Integer('Emails Sent', readonly=True, copy=False)
    enquiry_whatsapp_count = fields.Integer('WhatsApp Opened', readonly=True, copy=False)
    enquiry_is_won = fields.Boolean(related='stage_id.is_won', string='Won')
    estimation_ids = fields.One2many('enquiry.estimation', 'lead_id')
    estimation_count = fields.Integer(compute='_compute_enquiry_counts')
    enquiry_project_ids = fields.One2many('project.project', 'enquiry_id')
    enquiry_project_count = fields.Integer(compute='_compute_enquiry_counts')
    enquiry_order_count = fields.Integer(compute='_compute_enquiry_counts')

    @api.depends('estimation_ids', 'enquiry_project_ids', 'order_ids')
    def _compute_enquiry_counts(self):
        for lead in self:
            lead.estimation_count = len(lead.estimation_ids)
            lead.enquiry_project_count = len(lead.enquiry_project_ids)
            lead.enquiry_order_count = len(lead.order_ids)

    @api.onchange('enquiry_sheet_id')
    def _onchange_enquiry_sheet(self):
        if self.enquiry_sheet_id:
            self.company_id = self.enquiry_sheet_id.company_id
            self.business_unit_id = self.enquiry_sheet_id.business_unit_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            sheet = self.env['enquiry.sheet'].browse(vals.get('enquiry_sheet_id'))
            if sheet:
                if not vals.get('company_id'):
                    vals['company_id'] = sheet.company_id.id
                if not vals.get('business_unit_id'):
                    vals['business_unit_id'] = sheet.business_unit_id.id
            elif vals.get('business_unit_id') and not vals.get('company_id'):
                vals['company_id'] = self.env['enquiry.business.unit'].browse(vals['business_unit_id']).company_id.id
            if not vals.get('enquiry_ref') and not self.env.context.get('enquiry_no_ref'):
                vals['enquiry_ref'] = self._next_enquiry_ref(sheet)
            if not vals.get('name'):
                vals['name'] = vals.get('project_name') or vals.get('enquiry_ref') or 'Enquiry'
        return super().create(vals_list)

    @api.model
    def _next_enquiry_ref(self, sheet):
        number = self.env['ir.sequence'].sudo().next_by_code('enquiry.number')
        return 'ENQ/%s/%s/%s' % (
            sheet.ref_code or 'OPS', fields.Date.context_today(self).strftime('%y'), number)

    def _set_enquiry_stage(self, xmlid, status=False):
        stage = self.env.ref(xmlid, raise_if_not_found=False)
        for lead in self:
            vals = {}
            if stage and not lead.stage_id.is_won:
                vals['stage_id'] = stage.id
            if status:
                vals['enquiry_status'] = status
            if vals:
                lead.write(vals)

    # ------------------------------------------------------------------ process
    def action_create_estimation(self):
        self.ensure_one()
        if not self.partner_id:
            raise UserError('Select the customer before making an estimation.')
        estimation = self.env['enquiry.estimation'].create({
            'lead_id': self.id, 'estimation_type': self.enquiry_sheet_id.estimation_type or 'general',
            **self._estimation_values()})
        self._set_enquiry_stage('crm.stage_lead2')
        return estimation._form_action()

    def _estimation_values(self):
        self.ensure_one()
        partner = self.partner_id
        vals = {
            'company_id': (self.company_id or self.env.company).id,
            'partner_id': partner.commercial_partner_id.id,
            'business_unit_id': self.business_unit_id.id,
            'enquiry_sheet_id': self.enquiry_sheet_id.id,
            'project_name': self.project_name or self.name,
            'project_location': self.project_location,
            'attention': self.contact_name or (partner.name if partner.parent_id else False),
            'tel': self.phone or partner.phone,
            'email': self.email_from or partner.email,
            'customer_enquiry_ref': self.enquiry_ref,
            'consultant': self.consultant_id.name,
            'main_contractor': self.main_contractor_id.name,
            'employer': self.end_client_id.name,
            'is_demo': self.is_demo,
        }
        if self.enquiry_sheet_id.estimation_type != 'door':
            vals['scope'] = self.work_category or 'Scope of work'
        return vals

    def action_open_estimations(self):
        self.ensure_one()
        if len(self.estimation_ids) == 1:
            return self.estimation_ids._form_action()
        action = self.env['ir.actions.act_window']._for_xml_id('crm_enquiry_saaskul.action_estimation')
        action.update(domain=[('lead_id', '=', self.id)], context={'default_lead_id': self.id})
        return action

    def action_open_enquiry_orders(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Quotations', 'res_model': 'sale.order',
                'views': [(False, 'tree'), (False, 'form')], 'domain': [('opportunity_id', '=', self.id)]}

    def action_open_enquiry_projects(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Projects', 'res_model': 'project.project',
                'views': [(False, 'tree'), (False, 'form')], 'domain': [('enquiry_id', '=', self.id)]}

    def action_lpo_received(self):
        """LPO received: the latest quotation becomes the sales order and the enquiry is won."""
        for lead in self:
            if not lead.lpo_ref:
                raise UserError('Enter the customer order (LPO) number first.')
            orders = lead.order_ids.filtered(lambda order: order.state in ('draft', 'sent')).sorted('id')
            if orders:
                orders[-1].client_order_ref = lead.lpo_ref
                orders[-1].action_confirm()
            lead.write({'lpo_date': lead.lpo_date or fields.Date.context_today(lead), 'enquiry_status': 'received PO'})
            lead.action_set_won()

    def action_regret(self):
        """Out of scope or declined. The enquiry stays in the register."""
        self._set_enquiry_stage('crm_enquiry_saaskul.stage_lost', 'send regret')

    def action_create_project(self):
        self.ensure_one()
        if not self.enquiry_project_ids:
            self.env['project.project'].create(self._project_values())
        return {'type': 'ir.actions.act_window', 'name': 'Project', 'res_model': 'project.project',
                'res_id': self.enquiry_project_ids[:1].id, 'views': [(False, 'form')]}

    def _project_values(self):
        self.ensure_one()
        return {
            'name': self.project_name or self.name,
            'partner_id': self.partner_id.id,
            'company_id': (self.company_id or self.env.company).id,
            'business_unit_id': self.business_unit_id.id,
            'enquiry_id': self.id,
            'is_demo': self.is_demo,
        }

    # ------------------------------------------------------------------ message to the client
    def _quotation_estimation(self):
        """The latest approved estimation: its quotation can go to the client."""
        return self.estimation_ids.filtered(lambda e: e.state in ('approved', 'quoted')).sorted('id')[-1:]

    def _whatsapp_number(self, phone=None):
        """Digits with the country code, as wa.me needs. A local number gets the code of the company's country."""
        self.ensure_one()
        text = (self.phone or self.partner_id.phone or '') if phone is None else phone
        found = re.search(r'\+?\d[\d \-()]{5,18}\d', text)
        if not found:
            return ''
        number = found.group(0)
        digits = re.sub(r'\D', '', number)
        code = str((self.company_id or self.env.company).country_id.phone_code or '')
        if digits.startswith('00'):
            digits = digits[2:]
        elif code and not number.startswith('+') and (digits.startswith('0') or len(digits) <= 9):
            digits = code + digits.lstrip('0')
        if code and digits.startswith(code + '0'):  # +971 (0)50 ...
            digits = code + digits[len(code):].lstrip('0')
        return digits if 10 <= len(digits) <= 15 else ''

    def _open_enquiry_send(self, channel, name):
        self.ensure_one()
        view = self.env.ref('crm_enquiry_saaskul.view_enquiry_send_%s' % channel)
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': 'enquiry.send', 'target': 'new',
                'views': [(view.id, 'form')], 'context': {'default_lead_id': self.id, 'default_channel': channel}}

    def action_enquiry_email(self):
        return self._open_enquiry_send('email', 'Send Email')

    def action_enquiry_whatsapp(self):
        return self._open_enquiry_send('whatsapp', 'Send WhatsApp')

    # ------------------------------------------------------------------ list buttons
    def action_download_sheet(self):
        """Excel of the open sheet, or of the ticked rows."""
        url = '/crm_enquiry_saaskul/enquiries.xlsx?cids=%s' % ','.join(str(i) for i in self.env.companies.ids)
        if self:
            url += '&ids=%s' % ','.join(str(i) for i in self.ids)
        elif self.env.context.get('default_enquiry_sheet_id'):
            url += '&sheet=%s' % self.env.context['default_enquiry_sheet_id']
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'self'}

    def action_download_all_sheets(self):
        """One workbook with every tab."""
        return self.browse().with_context(default_enquiry_sheet_id=False).action_download_sheet()

    def action_load_enquiry_demo(self):
        created = self.env['enquiry.demo'].load()
        return self._notify_reload('%s enquiries loaded.' % created if created else 'The enquiries are already loaded.')

    def action_remove_enquiry_demo(self):
        removed = self.env['enquiry.demo'].remove()
        return self._notify_reload('%s enquiries removed.' % removed)

    def _notify_reload(self, message):
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'message': message, 'type': 'success', 'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}

    # ------------------------------------------------------------------ email -> enquiry
    @api.model
    def message_new(self, msg_dict, custom_values=None):
        server = self.env['fetchmail.server'].sudo().browse(
            self.env.context.get('default_fetchmail_server_id')).exists()
        if not server.is_enquiry_mailbox:
            return super().message_new(msg_dict, custom_values=custom_values)
        subject = msg_dict.get('subject') or ''
        existing = self._find_by_reference(subject)
        if existing:
            return existing  # the email is added to that enquiry
        body = html2plaintext(str(msg_dict.get('body') or ''))
        text = '%s %s' % (subject, body)
        sheet = server._enquiry_sheet_for(text)
        name = re.sub(r'^\s*((re|fw|fwd)\s*:\s*)+', '', subject, flags=re.I).strip() or 'Email enquiry'
        sender = re.match(r'\s*"?([^"<]*?)"?\s*<', msg_dict.get('from') or '')
        phone = re.search(r'(?:\+|00)\d[\d \-()]{7,16}\d', body)
        values = {
            'name': name, 'project_name': name, 'type': 'opportunity', 'from_email': True,
            'enquiry_sheet_id': sheet.id, 'company_id': sheet.company_id.id or server.enquiry_company_id.id,
            'contact_name': sender.group(1).strip() if sender else False,
            'phone': ' '.join(phone.group(0).split()) if phone else False,
            'enquiry_status': 'New - from email', 'description': msg_dict.get('body'),
            'tender_type': 'tender' if re.search(r'\btender\b', text, re.I) else 'jih',
        }
        values.update(custom_values or {})
        return super().message_new(msg_dict, custom_values=values)

    @api.model
    def _find_by_reference(self, text):
        """An email that quotes ENQ/... or QT/... belongs to that enquiry."""
        for ref in re.findall(r'\b(?:ENQ|QT)/[A-Z0-9]+/\d{2}/\d+', (text or '').upper()):
            field = 'enquiry_ref' if ref.startswith('ENQ') else 'quotation_ref'
            # the number must end there: 5761 is not 57615
            for lead in self.search([(field, 'ilike', ref)], order='id desc', limit=10):
                if re.search(re.escape(ref) + r'(?!\d)', (lead[field] or '').upper()):
                    return lead
        return self.browse()
