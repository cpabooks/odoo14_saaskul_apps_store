from urllib.parse import quote, urlencode

from markupsafe import Markup, escape

FONT = 'font-family:Arial,Helvetica,sans-serif;'
NAVY = '#1F3864'


def text(value):
    return escape(value or '').replace('\n', Markup('<br/>'))


def table(rows):
    return Markup(
        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="%sfont-size:14px;">%s</table>'
    ) % (FONT, Markup('').join(Markup(
        '<tr><td style="padding:5px 0;color:#64748b;width:150px;vertical-align:top;">%s</td>'
        '<td style="padding:5px 0;color:#0f172a;font-weight:700;">%s</td></tr>') % row for row in rows))


def box(title, color, inner):
    return Markup(
        '<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="border-collapse:separate;'
        'border:1px solid #dbe3ee;border-left:4px solid %s;border-radius:6px;margin:0 0 14px;%s">'
        '<tr><td style="background:#eef4fb;border-bottom:1px solid #dbe3ee;padding:8px 14px;font-weight:700;color:%s;'
        'font-size:14px;">%s</td></tr><tr><td style="padding:8px 14px;font-size:14px;color:#0f172a;">%s</td></tr></table>'
    ) % (color, FONT, color, title, inner)


def button(label, url):
    return Markup(
        '<p style="margin:0 0 18px;text-align:center;"><a href="%s" style="display:inline-block;background:%s;color:#ffffff;'
        'text-decoration:none;font-weight:700;padding:12px 26px;border-radius:6px;">%s</a></p>') % (url, NAVY, label)


def page(title, subtitle, name, intro, content, closing, signature):
    sign = Markup('<p style="margin:0;">%s<br/><b>%s</b>%s</p>') % (
        signature[0], signature[1], Markup('').join(Markup('<br/>%s') % line for line in signature[2:]))
    return Markup(
        '<div style="background:#f1f5f9;padding:20px 0;"><table role="presentation" align="center" width="640" '
        'cellpadding="0" cellspacing="0" style="max-width:640px;width:100%%;margin:0 auto;background:#ffffff;'
        'border:1px solid #e2e8f0;border-collapse:separate;border-radius:8px;%s">'
        '<tr><td style="background:%s;color:#ffffff;padding:18px 24px;border-radius:8px 8px 0 0;">'
        '<div style="font-size:19px;font-weight:700;">%s</div>'
        '<div style="font-size:13px;color:#D9E2F3;margin-top:3px;">%s</div></td></tr>'
        '<tr><td style="padding:22px 24px;font-size:14px;line-height:21px;color:#0f172a;">'
        '<p style="margin:0 0 12px;">Dear %s,</p><p style="margin:0 0 16px;">%s</p>%s'
        '<p style="margin:6px 0 18px;">%s</p>%s</td></tr></table></div>'
    ) % (FONT, NAVY, title or '', subtitle, name, text(intro), content, text(closing), sign)


def company_signature(company):
    contact = ' | '.join(filter(None, (company.phone, company.email)))
    return [line for line in ('Best regards,', company.name, contact, company.website) if line]


def gmail_compose(to, cc, subject, body):
    """Opens a ready message in the user's own Gmail."""
    query = urlencode({'view': 'cm', 'fs': 1, 'to': to, 'cc': cc or '', 'su': subject or '', 'body': body}, quote_via=quote)
    return {'type': 'ir.actions.act_url', 'url': 'https://mail.google.com/mail/?%s' % query, 'target': 'new'}
