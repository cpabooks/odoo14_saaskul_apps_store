import base64
import json
import secrets
import socket
import threading
from email.utils import getaddresses, parseaddr

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import formataddr

SCRIPT_HOST = 'https://script.google.com/'
SCRIPT = '''const KEY = %s;

function doPost(e) {
  let answer;
  try {
    const data = JSON.parse(e.postData.contents);
    if (data.key !== KEY) answer = {error: 'Wrong key'};
    else if (data.test) answer = {ok: true, email: Gmail.Users.getProfile('me').emailAddress};
    else answer = {ok: true, id: Gmail.Users.Messages.send({raw: data.raw}, 'me').id};
  } catch (err) {
    answer = {error: String(err)};
  }
  return ContentService.createTextOutput(JSON.stringify(answer)).setMimeType(ContentService.MimeType.JSON);
}
'''


class GmailScriptSession:
    """Takes the place of an SMTP connection: the ready email goes to the user's own Gmail script over HTTPS."""

    def __init__(self, server, sender=None):
        self.url, self.key = server.gmail_script_url.strip(), server.gmail_script_key
        self.mail_server_name = server.name
        # Gmail sends from its own address: keep the name of the sender
        self.smtp_from = formataddr((parseaddr(str(sender or ''))[0], server.smtp_user))

    def _post(self, **data):
        try:
            response = requests.post(self.url, data=json.dumps(dict(data, key=self.key)), timeout=60,
                                     headers={'Content-Type': 'application/json'})
        except requests.RequestException as error:
            raise UserError('The Gmail script could not be reached (%s).' % type(error).__name__)
        try:
            answer = response.json()
        except ValueError:
            raise UserError('The Gmail script did not answer. In Deploy > Manage deployments, "Who has access" must be '
                            'Anyone, and the URL must end with /exec.')
        if not answer.get('ok'):
            raise UserError('Gmail: %s' % (answer.get('error') or 'unknown error'))
        return answer

    def send_message(self, message, smtp_from, smtp_to_list):
        del message['Return-Path']
        shown = {address.lower() for _name, address in getaddresses(
            message.get_all('To', []) + message.get_all('Cc', []) + message.get_all('Bcc', []))}
        hidden = [address for address in smtp_to_list if address.lower() not in shown]
        if hidden:  # Gmail sends to the addresses in the headers only
            hidden += message.get_all('Bcc', [])
            del message['Bcc']
            message['Bcc'] = ', '.join(hidden)
        self._post(raw=base64.urlsafe_b64encode(message.as_bytes()).decode())

    def test(self):
        return self._post(test=True).get('email')

    def quit(self):
        pass

    close = quit


class IrMailServer(models.Model):
    _inherit = 'ir.mail_server'

    gmail_script_url = fields.Char('Web App URL', copy=False, groups='base.group_system')
    gmail_script_key = fields.Char(
        copy=False, readonly=True, groups='base.group_system', default=lambda self: secrets.token_urlsafe(32))
    gmail_script = fields.Text('Script', compute='_compute_gmail_script', groups='base.group_system')

    @api.depends('gmail_script_key')
    def _compute_gmail_script(self):
        for server in self:
            server.gmail_script = SCRIPT % json.dumps(server.gmail_script_key or '')

    @api.constrains('gmail_script_url')
    def _check_gmail_script_url(self):
        for server in self:
            if server.gmail_script_url and not server.gmail_script_url.strip().startswith(SCRIPT_HOST):
                raise UserError('The Web App URL must start with %s' % SCRIPT_HOST)

    def connect(self, host=None, port=None, user=None, password=None, encryption=None, smtp_debug=False,
                mail_server_id=None):
        server = self.env['ir.mail_server']
        if mail_server_id:
            server = self.sudo().browse(mail_server_id)
        elif not host:
            server = self._default_mail_server()
        if server.sudo().gmail_script_url and not getattr(threading.current_thread(), 'testing', False):
            return GmailScriptSession(server.sudo(), server.smtp_user)
        return super().connect(
            host=host, port=port, user=user, password=password, encryption=encryption, smtp_debug=smtp_debug,
            mail_server_id=mail_server_id)

    @api.model
    def _default_mail_server(self):
        return self.sudo().search([], order='sequence', limit=1)

    def test_smtp_connection(self):
        scripted = self.filtered('gmail_script_url')
        if not scripted:
            return super().test_smtp_connection()
        found = [GmailScriptSession(server).test() for server in scripted]
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'message': 'Connected. Emails are sent by %s.' % ', '.join(filter(None, found)), 'type': 'success'}}

    @api.model
    def _action_outgoing_email(self):
        """The menu opens the mail account itself: the standard list is only shown in debug mode."""
        server = self.search([('smtp_user', 'like', '@')], order='sequence, id', limit=1)
        if not server:
            return self.env['ir.actions.act_window']._for_xml_id('base.action_ir_mail_server_list')
        return {
            'type': 'ir.actions.act_window', 'name': 'Outgoing Email', 'res_model': self._name, 'res_id': server.id,
            'view_mode': 'form', 'views': [(self.env.ref('crm_enquiry_saaskul.view_outgoing_email_form').id, 'form')],
        }

    # ------------------------------------------------------------------ used by the send popups
    @api.model
    def _client_sender(self, company):
        """The connected mail account: a reply then comes back to the enquiry mailbox."""
        server = self.sudo().search([('smtp_user', 'like', '@')], order='sequence, id', limit=1)
        return formataddr((company.name, server.smtp_user or company.email or self.env.user.email or ''))

    @api.model
    def _check_reachable(self, email_from):
        """A blocked mail port is told at once, not after a one minute wait."""
        server = self._default_mail_server()
        if not server:
            raise UserError('No outgoing mail server is set (Enquiry CRM > Setup > Outgoing Email).')
        if server.gmail_script_url:
            return
        try:
            socket.create_connection((server.smtp_host, server.smtp_port), timeout=6).close()
        except OSError:
            raise UserError(
                'This server cannot reach %s (port %s): the hosting company blocks outgoing email. Nothing was sent.\n\n'
                'Use "Open in Gmail", or finish Enquiry CRM > Setup > Outgoing Email.' % (
                    server.smtp_host, server.smtp_port))

    @api.model
    def _send_now(self, **values):
        """Sends one email and tells the reason when it did not go."""
        mail = self.env['mail.mail'].sudo().create(values)
        mail.send(raise_exception=False)
        if mail.exists() and mail.state != 'sent':
            raise UserError('The email was not sent: %s' % (mail.failure_reason or 'mail server error'))
