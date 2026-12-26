from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

PERIODS = {'month': 1, 'quarter': 3, 'year': 12}


class CrmDashboard(models.AbstractModel):
    _name = 'enquiry.dashboard'
    _description = 'Enquiry Dashboard'

    @api.model
    def _base_domain(self, period, unit_id):
        domain = [('company_id', 'in', self.env.companies.ids), ('type', '=', 'opportunity')]
        if unit_id:
            domain.append(('business_unit_id', '=', int(unit_id)))
        months = PERIODS.get(period)
        if months:
            today = fields.Date.context_today(self)
            start = today.replace(day=1) - relativedelta(months=(today.month - 1) % months)
            domain.append(('receive_date', '>=', fields.Date.to_string(start)))
        return domain

    def _amounts(self, totals):
        """Amounts are in each company's currency: added up per currency, never mixed."""
        return [{'currency': currency, 'value': value} for currency, value in sorted(totals.items()) if value]

    @api.model
    def _groups(self, domain, fields_list):
        """(record of every field..., count, amount) for each combination."""
        Lead = self.env['crm.lead']
        for row in Lead.read_group(domain, ['expected_revenue:sum'], fields_list, lazy=False):
            records = [self.env[Lead._fields[name].comodel_name].browse(row[name] and row[name][0]) for name in fields_list]
            yield records + [row['__count'], row['expected_revenue'] or 0.0]

    @api.model
    def _total(self, domain):
        count, totals = 0, {}
        for company, number, value in self._groups(domain, ['company_id']):
            count += number
            currency = company.currency_id.name or ''
            totals[currency] = totals.get(currency, 0.0) + value
        return {'count': count, 'amounts': self._amounts(totals), 'domain': domain}

    @api.model
    def _grouped(self, base, field, won, lost, limit=12):
        rows = {}
        for record, company, stage, number, value in self._groups(base, [field, 'company_id', 'stage_id']):
            row = rows.setdefault(record.id, {
                'id': record.id or 0, 'name': record.display_name if record else 'Not set', 'count': 0, 'won': 0,
                'lost': 0, 'totals': {}, 'domain': base + [(field, '=', record.id)]})
            row['count'] += number
            row['won'] += number if stage in won else 0
            row['lost'] += number if stage in lost else 0
            currency = company.currency_id.name or ''
            row['totals'][currency] = row['totals'].get(currency, 0.0) + value
        result = sorted(rows.values(), key=lambda row: -row['count'])[:limit]
        for row in result:
            row['amounts'] = self._amounts(row.pop('totals'))
            closed = row['won'] + row['lost']
            row['rate'] = round(100.0 * row['won'] / closed) if closed else False
        return result

    @api.model
    def get_data(self, period='all', unit_id=False):
        Lead, Estimation = self.env['crm.lead'], self.env['enquiry.estimation']
        base = self._base_domain(period, unit_id)
        today = fields.Date.context_today(self)
        stages = self.env['crm.stage'].search([('team_id', '=', False)])
        won = stages.filtered('is_won')
        lost = self.env.ref('crm_enquiry_saaskul.stage_lost')
        is_open = base + [('stage_id', 'not in', (won | lost).ids)]
        unquoted = is_open + [('quotation_date', '=', False), ('quotation_ref', '=', False)]
        kpis = (
            ('all', 'Enquiries', 'fa-inbox', base),
            ('pending', 'Pending Quotation', 'fa-hourglass-half', unquoted),
            ('quoted', 'Quoted, Open', 'fa-file-text-o',
             is_open + ['|', ('quotation_date', '!=', False), ('quotation_ref', '!=', False)]),
            ('won', 'Won / LPO', 'fa-trophy', base + [('stage_id', 'in', won.ids)]),
            ('lost', 'Regret / Lost', 'fa-ban', base + [('stage_id', 'in', lost.ids)]),
            ('late', 'Deadline Passed', 'fa-bell-o',
             unquoted + [('enquiry_deadline', '<', fields.Date.to_string(today))]),
        )
        counts = {stage.id: number for stage, number, _value in self._groups(base, ['stage_id'])}
        months, this_month = [], today.replace(day=1)
        for back in range(11, -1, -1):
            start = this_month - relativedelta(months=back)
            domain = base + [('receive_date', '>=', fields.Date.to_string(start)),
                             ('receive_date', '<', fields.Date.to_string(start + relativedelta(months=1)))]
            number = Lead.search_count(domain)
            if number or months:
                months.append({'name': start.strftime('%b %y'), 'count': number, 'domain': domain})
        deadlines = Lead.search(
            unquoted + [('enquiry_deadline', '>=', today)], order='enquiry_deadline', limit=8)
        waiting = [('company_id', 'in', self.env.companies.ids), ('state', 'in', ('submitted', 'dm_approved'))]
        if unit_id:
            waiting.append(('business_unit_id', '=', int(unit_id)))
        units = self.env['enquiry.business.unit'].search([('company_id', 'in', self.env.companies.ids)])
        return {
            'manager': self.env.user.has_group('crm_enquiry_saaskul.group_management_approval'),
            'samples': bool(Lead.search_count([('is_demo', '=', True)])),
            'units': [{'id': unit.id, 'name': unit.display_name} for unit in units],
            'kpis': [dict(self._total(domain), key=key, name=name, icon=icon) for key, name, icon, domain in kpis],
            'from_email': self._total(base + [('from_email', '=', True)]),
            'approvals': {'count': Estimation.search_count(waiting), 'domain': waiting},
            'stages': [{'id': stage.id, 'name': stage.name, 'count': counts.get(stage.id, 0),
                        'domain': base + [('stage_id', '=', stage.id)]} for stage in stages],
            'by_unit': self._grouped(base, 'business_unit_id', won, lost),
            'by_sales': self._grouped(base, 'sales_person_id', won, lost),
            'by_sheet': self._grouped(base, 'enquiry_sheet_id', won, lost),
            'months': months,
            'deadlines': [{
                'id': lead.id, 'name': lead.project_name or lead.name, 'customer': lead.partner_id.name or '',
                'date': lead.enquiry_deadline.strftime('%d %b %Y'), 'days': (lead.enquiry_deadline - today).days,
            } for lead in deadlines],
        }
