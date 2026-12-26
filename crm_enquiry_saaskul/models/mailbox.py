import email
import email.policy
import email.utils

from odoo import api, fields, models
from odoo.exceptions import UserError

PROVIDERS = {
    'gmail': ('imap.gmail.com', 993),
    'outlook': ('outlook.office365.com', 993),
    'yahoo': ('imap.mail.yahoo.com', 993),
}


def _words(text):
    return [word.strip().lower() for word in (text or '').split(',') if word.strip()]


class FetchmailServer(models.Model):
    _inherit = 'fetchmail.server'

    is_enquiry_mailbox = fields.Boolean()
    enquiry_provider = fields.Selection([
        ('gmail', 'Gmail / Google Workspace'), ('outlook', 'Outlook / Microsoft 365'), ('yahoo', 'Yahoo'),
        ('other', 'Other mail server')], default='gmail')
    enquiry_company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    enquiry_default_sheet_id = fields.Many2one(
        'enquiry.sheet', 'Default Sheet', help='Used when no sheet has a matching word.')
    enquiry_start_date = fields.Date('Emails From', default=fields.Date.context_today,
                                     help='Older unread emails in the mailbox are not turned into enquiries.')
    enquiry_words = fields.Char('Only With These Words',
                                help='Comma separated. Empty: every new email becomes an enquiry.')

    @api.onchange('enquiry_provider')
    def _onchange_enquiry_provider(self):
        if self.is_enquiry_mailbox and self.enquiry_provider in PROVIDERS:
            self.server, self.port = PROVIDERS[self.enquiry_provider]
            self.is_ssl = True

    @api.model_create_multi
    def create(self, vals_list):
        default = self.env.context.get('default_is_enquiry_mailbox')
        for vals in vals_list:
            if vals.get('is_enquiry_mailbox', default):
                host, port = PROVIDERS.get(vals.get('enquiry_provider') or 'gmail', (False, 993))
                vals.update(
                    is_enquiry_mailbox=True, server_type='imap', is_ssl=True, attach=True,
                    object_id=self.env['ir.model']._get_id('crm.lead'), server=vals.get('server') or host,
                    port=vals.get('port') or port, name=vals.get('name') or vals.get('user') or 'Enquiry mailbox')
        return super().create(vals_list)

    def action_enquiry_connect(self):
        self.ensure_one()
        if not self.user or not self.password:
            raise UserError('Enter the email address and the app password.')
        if self.enquiry_provider == 'gmail' and ' ' in self.password:
            self.password = self.password.replace(' ', '')  # Google shows it in groups of four
        self.button_confirm_login()
        self.env.ref('mail.ir_cron_mail_gateway_action').sudo().active = True
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'message': 'Connected. New emails become enquiries every few minutes.', 'type': 'success',
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}

    def _enquiry_sheet_for(self, text):
        text = (text or '').lower()
        sheets = self.env['enquiry.sheet'].sudo().search([])
        scores = {sheet: sum(text.count(word) for word in _words(sheet.keywords)) for sheet in sheets}
        best = max(sheets, key=scores.get, default=sheets)
        return best if best and scores[best] else self.enquiry_default_sheet_id or sheets[:1]

    def _enquiry_accepts(self, raw):
        """False for old unread mail, automatic replies, newsletters and mail without the wanted words."""
        self.ensure_one()
        raw = raw if isinstance(raw, bytes) else str(raw).encode('utf-8')
        mail = email.message_from_bytes(raw, policy=email.policy.SMTP)
        if (mail.get('Auto-Submitted') or 'no').lower() != 'no' or mail.get('List-Unsubscribe'):
            return False
        try:
            sent = email.utils.parsedate_to_datetime(str(mail.get('Date'))).date()
        except (TypeError, ValueError):
            sent = None
        if sent and self.enquiry_start_date and sent < self.enquiry_start_date:
            return False
        wanted = _words(self.enquiry_words)
        if wanted:
            body = mail.get_body(preferencelist=('plain', 'html'))
            text = ('%s %s' % (mail.get('Subject') or '', body.get_content() if body else '')).lower()
            return any(word in text for word in wanted)
        return True


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    @api.model
    def message_process(self, model, message, custom_values=None, save_original=False, strip_attachments=False,
                        thread_id=None):
        server_id = self.env.context.get('default_fetchmail_server_id')
        if server_id and model == 'crm.lead':
            server = self.env['fetchmail.server'].sudo().browse(server_id).exists()
            if server.is_enquiry_mailbox and not server._enquiry_accepts(getattr(message, 'data', message)):
                return False
        return super().message_process(
            model, message, custom_values=custom_values, save_original=save_original,
            strip_attachments=strip_attachments, thread_id=thread_id)
