import base64
import re
from urllib.parse import quote

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_amount, format_date

from ..tools import email_layout as layout
from ..tools.enquiry_card import render_enquiry_card

KINDS = ('thanks', 'receipt', 'followup', 'quotation')
COLORS = {'thanks': '#0d9488', 'receipt': '#7c3aed', 'followup': '#d97706', 'quotation': '#2563eb'}
# one message per card: subject, heading, message, closing
TEXTS = {
    'thanks': (
        'Thank you for your enquiry - %(ref)s - %(company)s', 'Thank You for Your Enquiry',
        'Thank you for contacting %(company)s. We have received your enquiry for %(project)s.\n\n'
        'We can support you with the following:',
        'Our team will contact you shortly to discuss your requirements.\n\n'
        'For any question, please reply to this message.'),
    'receipt': (
        'Enquiry received - %(ref)s - %(company)s', 'Enquiry Receipt',
        'This confirms that we have received your enquiry. Please keep the reference number below for any follow-up.',
        'Our estimation team is reviewing your enquiry and will come back to you with the quotation.\n\n'
        'If any detail above is not correct, please reply to this message.'),
    'followup': (
        'Follow-up on your enquiry - %(ref)s - %(company)s', 'Follow-up on Your Enquiry',
        'We are following up on your enquiry for %(project)s.\n\n'
        'To prepare a correct quotation, please share the following if not sent yet:',
        'Please reply with the documents, or with a convenient time for a call.\n\n'
        'Thank you, we look forward to hearing from you.'),
    'quotation': (
        'Quotation %(quotation)s - %(project)s - %(company)s', 'Our Quotation',
        'Thank you for the opportunity to quote for %(project)s. Please find our quotation details below.',
        'Please review it and let us know if you need any clarification.\n\n'
        'We look forward to receiving your confirmation.'),
}
DOCUMENTS = ['Drawings and item schedule', 'Bill of quantities (BOQ)', 'Project specification',
             'Project location and delivery schedule', 'Submission deadline']


class EnquirySend(models.TransientModel):
    _name = 'enquiry.send'
    _description = 'Send Email or WhatsApp to the Client'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade')
    channel = fields.Selection([('email', 'Email'), ('whatsapp', 'WhatsApp')], required=True, default='email')
    kind = fields.Char(default='receipt')  # the ticked card
    kind_thanks = fields.Boolean('Thank You (Products)')
    kind_receipt = fields.Boolean('Enquiry Receipt')
    kind_followup = fields.Boolean('Follow-up')
    kind_quotation = fields.Boolean('Quotation')
    estimation_id = fields.Many2one('enquiry.estimation', compute='_compute_estimation')
    # email
    subject = fields.Char()
    title = fields.Char('Email Heading')
    email_to = fields.Char('Email To')
    cc_partner_ids = fields.Many2many('res.partner', 'enquiry_send_cc_rel', string='Email CC')
    email_from = fields.Char('From')
    inc_attach = fields.Boolean('Attachment')
    lead_file_ids = fields.Many2many('ir.attachment', 'enquiry_send_avail_rel', compute='_compute_lead_files')
    pick_file_ids = fields.Many2many('ir.attachment', 'enquiry_send_pick_rel', string='Files of This Enquiry')
    new_file_ids = fields.Many2many('ir.attachment', 'enquiry_send_new_rel', string='Upload Files')
    # WhatsApp
    phone = fields.Char('WhatsApp Number')
    whatsapp_text = fields.Text('WhatsApp Text')
    card_image = fields.Binary(compute='_compute_preview')
    # both
    intro = fields.Text('Message')
    closing = fields.Text()
    body_html = fields.Html('Preview', compute='_compute_preview', sanitize=False)

    # ------------------------------------------------------------------ defaults
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        lead = self.env['crm.lead'].browse(self.env.context.get('default_lead_id')).exists()
        if not lead:
            return res
        kind = 'quotation' if lead._quotation_estimation() else 'receipt'
        res.update(
            lead_id=lead.id, kind=kind, email_to=lead.email_from or lead.partner_id.email,
            phone=lead._whatsapp_number() or lead.phone, email_from=self.env['ir.mail_server']._client_sender(lead.company_id or self.env.company),
            **{'kind_%s' % key: key == kind for key in KINDS})
        res.update(self.new({'lead_id': lead.id})._texts(kind))
        return {key: value for key, value in res.items() if key in fields_list}

    @api.depends('lead_id')
    def _compute_estimation(self):
        for wizard in self:
            wizard.estimation_id = wizard.lead_id._quotation_estimation() if wizard.lead_id else False

    @api.depends('lead_id')
    def _compute_lead_files(self):
        for wizard in self:
            lead = wizard.lead_id
            wizard.lead_file_ids = self.env['ir.attachment'].search([
                ('res_field', '=', False),
                '|', '&', ('res_model', '=', 'crm.lead'), ('res_id', 'in', lead.ids),
                '&', ('res_model', '=', 'enquiry.estimation'), ('res_id', 'in', lead.estimation_ids.ids),
            ], order='id desc', limit=100)

    @api.onchange('kind_thanks', 'kind_receipt', 'kind_followup', 'kind_quotation')
    def _onchange_kind(self):
        """One card at a time: subject, heading and texts follow it."""
        ticked = [key for key in KINDS if self['kind_%s' % key] and key != self.kind]
        kind = ticked[0] if ticked else self.kind
        for key in KINDS:
            self['kind_%s' % key] = key == kind
        if kind != self.kind:
            self.kind = kind
            self.update(self._texts(kind))

    # ------------------------------------------------------------------ content
    def _company(self):
        return self.lead_id.company_id or self.env.company

    def _texts(self, kind):
        lead = self.lead_id
        values = {'ref': lead.enquiry_ref or lead.name, 'company': self._company().name,
                  'project': lead.project_name or lead.name or 'your project',
                  'quotation': self.estimation_id.display_name or lead.quotation_ref or lead.enquiry_ref or ''}
        texts = dict(zip(('subject', 'title', 'intro', 'closing'), (text % values for text in TEXTS[kind])))
        texts['whatsapp_text'] = self._plain_text(kind, texts['intro'], texts['closing'])
        return texts

    def _box(self, kind):
        """Title and rows of the coloured box. A row without a label is a bullet."""
        lead = self.lead_id
        if kind == 'thanks':
            sheets = self.env['enquiry.sheet'].search([('company_id', '=', self._company().id)])
            return 'Our Products and Services', [('', sheet.name) for sheet in sheets] or [('', self._company().name)]
        if kind == 'followup':
            return 'Required Documents', [('', item) for item in DOCUMENTS]
        rows = [('Project', lead.project_name or lead.name), ('Location', lead.project_location)]
        if kind == 'quotation':
            estimation = self.estimation_id
            rows.insert(0, ('Quotation', estimation.display_name or lead.quotation_ref))
            if estimation:
                rows += [('Date', format_date(self.env, estimation.date)),
                         ('Total (excl. VAT)', format_amount(self.env, estimation.amount_untaxed, estimation.currency_id))]
            elif lead.expected_revenue:
                rows += [('Date', lead.quotation_date and format_date(self.env, lead.quotation_date)),
                         ('Amount', format_amount(self.env, lead.expected_revenue, lead.company_currency))]
            rows.append(('Enquiry Ref.', lead.enquiry_ref))
            return 'Quotation Details', [row for row in rows if row[1]]
        rows = [('Reference', lead.enquiry_ref)] + rows + [
            ('Scope', lead.work_category), ('Company', lead.partner_id.name), ('Contact', lead.contact_name),
            ('Phone', lead.phone), ('Email', lead.email_from),
            ('Received', lead.receive_date and format_date(self.env, lead.receive_date))]
        return 'Enquiry Details', [row for row in rows if row[1]]

    def _client_name(self):
        return self.lead_id.contact_name or self.lead_id.partner_id.name or 'Sir / Madam'

    def _signature(self):
        return layout.company_signature(self._company())

    def _plain_text(self, kind, intro, closing, bold='*'):
        box, rows = self._box(kind)
        lines = ['%s: %s' % row if row[0] else '- %s' % row[1] for row in rows]
        return '\n\n'.join(filter(None, (
            'Dear %s,' % self._client_name(), intro, '%s%s%s\n%s' % (bold, box, bold, '\n'.join(lines)),
            closing, '\n'.join(self._signature()))))

    def _body(self):
        self.ensure_one()
        title, rows = self._box(self.kind)
        if rows and not rows[0][0]:
            inner = Markup('<ul style="margin:0;padding-left:20px;line-height:22px;">%s</ul>') % Markup('').join(
                Markup('<li>%s</li>') % value for _label, value in rows)
        else:
            inner = layout.table(rows)
        return layout.page(
            self.title, ' - '.join(filter(None, (self._company().name, self.lead_id.enquiry_ref))), self._client_name(),
            self.intro, layout.box(title, COLORS[self.kind], inner), self.closing, self._signature())

    @api.depends('lead_id', 'kind', 'title', 'intro', 'closing', 'channel')
    def _compute_preview(self):
        for wizard in self:
            ready = wizard.lead_id and wizard.kind in KINDS
            wizard.body_html = wizard._body() if ready and wizard.channel == 'email' else False
            wizard.card_image = False
            if ready and wizard.channel == 'whatsapp':
                box, rows = wizard._box(wizard.kind)
                wizard.card_image = base64.b64encode(render_enquiry_card(
                    wizard.title or '', 'Dear %s,' % wizard._client_name(), [], wizard.intro or '', box,
                    [(label or '\u2022', value) for label, value in rows], wizard.closing or '', wizard._signature(),
                    color=COLORS[wizard.kind]))

    # ------------------------------------------------------------------ email
    def _emails(self):
        parts = [part.strip() for part in re.split(r'[;,]', self.email_to or '') if part.strip()]
        if not parts or not all(re.search(r'[^@\s<]+@[^@\s>]+\.[^@\s>]+', part) for part in parts):
            raise UserError('Enter a correct Email To.')
        missing = self.cc_partner_ids.filtered(lambda partner: not partner.email)
        if missing:
            raise UserError('These contacts have no email: %s' % ', '.join(missing.mapped('display_name')))
        return ', '.join(parts), ', '.join(self.cc_partner_ids.mapped('email'))

    def _files(self):
        files = self.env['ir.attachment']
        if self.inc_attach:
            files = self.pick_file_ids | self.new_file_ids
            if not files:
                raise UserError('Pick or upload the file to attach, or untick Attachment.')
            files.check_access('read')
            self.new_file_ids.write({'res_model': 'crm.lead', 'res_id': self.lead_id.id})
        if self.kind == 'quotation' and self.estimation_id:
            pdf = self.env['ir.actions.report']._render_qweb_pdf(
                'crm_enquiry_saaskul.report_quotation', self.estimation_id.ids)[0]
            files |= self.env['ir.attachment'].create({
                'name': 'Quotation %s.pdf' % self.estimation_id.display_name.replace('/', '-'), 'raw': pdf,
                'mimetype': 'application/pdf', 'res_model': 'crm.lead', 'res_id': self.lead_id.id})
        return files

    def _kind_label(self):
        return self._fields['kind_%s' % self.kind].string

    def action_send_email(self):
        self.ensure_one()
        to, cc = self._emails()
        if not self.subject:
            raise UserError('Enter a subject.')
        self.env['ir.mail_server']._check_reachable(self.email_from)
        files = self._files()
        body = self._body()
        message = self.lead_id.message_post(
            body=Markup('<p>Email <b>%s</b> to %s%s</p>%s') % (
                self._kind_label(), to, ' (CC: %s)' % cc if cc else '', body),
            subject=self.subject, email_from=self.email_from, subtype_xmlid='mail.mt_note', attachment_ids=files.ids)
        # same message id as the note: the client's answer is added to this enquiry
        self.env['ir.mail_server']._send_now(
            mail_message_id=message.id, email_from=self.email_from, reply_to=self.email_from, email_to=to, email_cc=cc,
            subject=self.subject, body_html=body, attachment_ids=[(6, 0, files.ids)], auto_delete=False)
        self._remember('enquiry_email_count', email=to)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'message': 'Email sent to %s.' % to, 'type': 'success', 'next': {'type': 'ir.actions.act_window_close'}}}

    def action_open_gmail(self):
        """The same text in a new Gmail message, sent by hand from the user's own Gmail."""
        self.ensure_one()
        to, cc = self._emails()
        self._remember(False, email=to)
        return layout.gmail_compose(
            to, cc, self.subject, self._plain_text(self.kind, self.intro, self.closing, bold=''))

    # ------------------------------------------------------------------ WhatsApp
    def action_open_whatsapp(self):
        self.ensure_one()
        number = self.lead_id._whatsapp_number(self.phone or '')
        if not number:
            raise UserError('Enter the WhatsApp number with the country code, e.g. +1 555 010 0100.')
        self.lead_id.message_post(
            body=Markup('<p>WhatsApp <b>%s</b> opened for +%s</p>%s') % (
                self._kind_label(), number, escape(self.whatsapp_text or '').replace('\n', Markup('<br/>'))),
            subtype_xmlid='mail.mt_note')
        self._remember('enquiry_whatsapp_count', phone='+%s' % number)
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': 'https://wa.me/%s?text=%s' % (number, quote(self.whatsapp_text or ''))}

    # ------------------------------------------------------------------ after sending
    def _remember(self, counter, email=False, phone=False):
        """Counts the message and keeps a newly typed address or number on the enquiry."""
        lead = self.lead_id
        values = {counter: lead[counter] + 1} if counter else {}
        if email and not lead.email_from:
            values['email_from'] = email.split(',')[0].strip()
        if phone and not lead.phone:
            values['phone'] = phone
        if values:
            lead.write(values)
