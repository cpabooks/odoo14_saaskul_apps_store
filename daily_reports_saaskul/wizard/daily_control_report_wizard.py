# -*- coding: utf-8 -*-

import base64
import calendar
import io
import json
from collections import OrderedDict
from datetime import timedelta
from html import escape
from urllib.parse import quote

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class DailyControlReportWizard(models.TransientModel):
    _name = 'daily.control.report.wizard'
    _description = 'Daily Control Report Wizard'

    period_type = fields.Selection([
        ('day', 'Daily'),
        ('week', 'Weekly'),
        ('month', 'Monthly'),
    ], string='Period Type', required=True, default='day')
    base_date = fields.Date(string='Base Date', required=True, default=lambda self: self._default_base_date())
    date_from = fields.Date(string='Date From', required=True, default=lambda self: self._default_base_date())
    date_to = fields.Date(string='Date To', required=True, default=lambda self: self._default_base_date())
    company_ids = fields.Many2many(
        'res.company',
        'daily_control_report_company_rel',
        'wizard_id',
        'company_id',
        string='Companies',
        default=lambda self: self.env.companies,
    )
    branch_id = fields.Many2one('res.company', string='Branch', domain="[('id', 'in', company_ids)]")
    chart_preview_html = fields.Html(string='Charts', compute='_compute_preview_html', sanitize=False, readonly=True)
    cash_summary_preview_html = fields.Html(string='Cash Summary Preview', compute='_compute_preview_html', sanitize=False, readonly=True)
    summary_preview_html = fields.Html(string='Summary Preview', compute='_compute_preview_html', sanitize=False, readonly=True)
    transaction_preview_html = fields.Html(string='Transaction Preview', compute='_compute_preview_html', sanitize=False, readonly=True)
    analysis_preview_html = fields.Html(string='Analysis Preview', compute='_compute_preview_html', sanitize=False, readonly=True)
    source_note = fields.Text(string='Source Note', compute='_compute_preview_html', readonly=True)
    export_file = fields.Binary(string='Excel File', readonly=True)
    export_filename = fields.Char(string='Excel Filename', readonly=True)

    @api.model
    def _default_base_date(self):
        return fields.Date.context_today(self) - timedelta(days=1)

    @api.onchange('period_type', 'base_date')
    def _onchange_period_or_base_date(self):
        if not self.base_date:
            return
        if self.period_type == 'day':
            self.date_from = self.base_date
            self.date_to = self.base_date
        elif self.period_type == 'week':
            self.date_from = self.base_date - timedelta(days=self.base_date.weekday())
            self.date_to = self.date_from + timedelta(days=6)
        else:
            self.date_from = self.base_date.replace(day=1)
            self.date_to = self.date_from + relativedelta(months=1) - timedelta(days=1)

    @api.depends('period_type', 'base_date', 'date_from', 'date_to', 'company_ids', 'branch_id')
    def _compute_preview_html(self):
        for wizard in self:
            payload = wizard._build_report_payload()
            wizard.chart_preview_html = payload['chart_html']
            wizard.cash_summary_preview_html = payload['cash_summary_html']
            wizard.summary_preview_html = payload['summary_html']
            wizard.transaction_preview_html = payload['transaction_html']
            wizard.analysis_preview_html = payload['analysis_html']
            wizard.source_note = payload['source_note']

    def action_print_report(self):
        self.ensure_one()
        return self.env.ref('daily_reports_saaskul.action_daily_control_report_pdf').report_action(
            self,
            data={'wizard_id': self.id},
        )

    def action_print_daily_transaction_report(self):
        self.ensure_one()
        report_date = self.base_date or self.date_to or self.date_from or self._default_base_date()
        company = self.branch_id or self.env.company
        wizard = self.env['daily.transaction.report'].with_company(company).create({
            'date': report_date,
        })
        return wizard.with_company(company).check_report()

    def action_print_sales_analysis_report(self):
        self.ensure_one()
        date_from, date_to = self._get_selected_range()
        wizard = self.env['daily.sales.analysis'].create({
            'start_date': date_from,
            'end_date': date_to,
        })
        return wizard.check_report()

    def action_print_daily_invoice_report(self):
        self.ensure_one()
        date_from, date_to = self._get_selected_range()
        wizard = self.env['daily.invoice.report'].create({
            'start_date': date_from,
            'end_date': date_to,
            'invoice_bill_options': False,
        })
        return wizard.check_report()

    def action_export_excel(self):
        self.ensure_one()
        try:
            import xlsxwriter
        except ImportError:
            raise UserError('xlsxwriter is required to export Excel files.')

        payload = self._build_report_payload()
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})

        title_fmt = workbook.add_format({'bold': True, 'font_size': 13, 'font_name': 'Arial'})
        header_fmt = workbook.add_format({
            'bold': True,
            'bg_color': '#30475A',
            'font_color': '#FFFFFF',
            'border': 1,
            'font_name': 'Arial',
        })
        text_fmt = workbook.add_format({'border': 1, 'font_name': 'Arial'})
        num_fmt = workbook.add_format({'border': 1, 'font_name': 'Arial', 'num_format': '#,##0.00'})
        total_fmt = workbook.add_format({
            'bold': True,
            'bg_color': '#EEF1F5',
            'border': 1,
            'font_name': 'Arial',
            'num_format': '#,##0.00',
        })
        total_text_fmt = workbook.add_format({
            'bold': True,
            'bg_color': '#EEF1F5',
            'border': 1,
            'font_name': 'Arial',
        })

        cash_sheet = workbook.add_worksheet('Cash Summary')
        cash_sheet.freeze_panes(1, 1)
        cash_headers = [
            'Branch Name',
            'Opening',
            payload['cash_summary']['today_label'],
            'Cash In',
            'Cash Out',
            'Closing Balance',
        ]
        cash_sheet.write_row(0, 0, cash_headers, header_fmt)
        for row_index, cash_row in enumerate(payload['cash_summary']['rows'], start=1):
            cash_sheet.write(row_index, 0, cash_row['branch_name'], text_fmt)
            cash_sheet.write_number(row_index, 1, cash_row['opening'], num_fmt)
            cash_sheet.write_number(row_index, 2, cash_row['today_sales'], num_fmt)
            cash_sheet.write_number(row_index, 3, cash_row['cash_in'], num_fmt)
            cash_sheet.write_number(row_index, 4, cash_row['cash_out'], num_fmt)
            cash_sheet.write_number(row_index, 5, cash_row['closing_balance'], num_fmt)
        cash_last_row = len(payload['cash_summary']['rows']) + 1
        cash_totals = payload['cash_summary']['totals']
        cash_sheet.write(cash_last_row, 0, 'Total', total_text_fmt)
        cash_sheet.write_number(cash_last_row, 1, cash_totals['opening'], total_fmt)
        cash_sheet.write_number(cash_last_row, 2, cash_totals['today_sales'], total_fmt)
        cash_sheet.write_number(cash_last_row, 3, cash_totals['cash_in'], total_fmt)
        cash_sheet.write_number(cash_last_row, 4, cash_totals['cash_out'], total_fmt)
        cash_sheet.write_number(cash_last_row, 5, cash_totals['closing_balance'], total_fmt)
        cash_sheet.set_column(0, 0, 28)
        cash_sheet.set_column(1, 5, 18)

        summary_sheet = workbook.add_worksheet('Summary')
        summary_sheet.freeze_panes(1, 1)
        summary_sheet.write_row(0, 0, ['Date', 'Sales', 'Bills', 'Sale Diff', 'Cash Received', 'Cash Payment', 'Payment Diff'], header_fmt)
        for row_index, row in enumerate(payload['summary']['rows'], start=1):
            summary_sheet.write(row_index, 0, row['date'].strftime('%d %b %Y'), text_fmt)
            summary_sheet.write_number(row_index, 1, row['sales'], num_fmt)
            summary_sheet.write_number(row_index, 2, row['bills'], num_fmt)
            summary_sheet.write_number(row_index, 3, row['sale_diff'], num_fmt)
            summary_sheet.write_number(row_index, 4, row['cash_received'], num_fmt)
            summary_sheet.write_number(row_index, 5, row['cash_payment'], num_fmt)
            summary_sheet.write_number(row_index, 6, row['payment_diff'], num_fmt)
        last_row = len(payload['summary']['rows']) + 1
        totals = payload['summary']['totals']
        summary_sheet.write(last_row, 0, 'Total', total_text_fmt)
        summary_sheet.write_number(last_row, 1, totals['sales'], total_fmt)
        summary_sheet.write_number(last_row, 2, totals['bills'], total_fmt)
        summary_sheet.write_number(last_row, 3, totals['sale_diff'], total_fmt)
        summary_sheet.write_number(last_row, 4, totals['cash_received'], total_fmt)
        summary_sheet.write_number(last_row, 5, totals['cash_payment'], total_fmt)
        summary_sheet.write_number(last_row, 6, totals['payment_diff'], total_fmt)
        summary_sheet.set_column(0, 0, 14)
        summary_sheet.set_column(1, 6, 16)

        transaction_sheet = workbook.add_worksheet('Transactions')
        row = 0
        row = self._write_excel_section(
            transaction_sheet, row, 'A. Invoices',
            ['Invoice Number', 'Partner', 'Payment Status', 'Sales Man', 'Payment Term', 'Amount Incl. Tax', 'Due Amount'],
            payload['transaction']['invoices'],
            ['number', 'partner', 'payment_status', 'sales_man', 'payment_term', 'amount_incl_tax', 'due_amount'],
            title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt,
            [payload['transaction']['invoice_total'], payload['transaction']['invoice_due_total']],
            total_label_colspan=5,
        )
        row = self._write_excel_section(
            transaction_sheet, row, 'B. Received Money Cash',
            ['RV Number', 'Partner', 'Invoice Number', 'Invoice Date', 'Amount'],
            payload['transaction']['received_money_cash'],
            ['rv_number', 'partner', 'invoice_number', 'invoice_date', 'amount'],
            title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt,
            [payload['transaction']['received_total']],
            total_label_colspan=4,
        )
        row = self._write_excel_section(
            transaction_sheet, row, 'C. Bills',
            ['Bill Number', 'Partner', 'Payment Status', 'Payment Term', 'Amount Incl. Tax', 'Due Amount'],
            payload['transaction']['bills'],
            ['number', 'partner', 'payment_status', 'payment_term', 'amount_incl_tax', 'due_amount'],
            title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt,
            [payload['transaction']['bill_total'], payload['transaction']['bill_due_total']],
            total_label_colspan=4,
        )
        row = self._write_excel_section(
            transaction_sheet, row, 'D. Paid Bills Cash',
            ['PV Number', 'Partner', 'Bill Number', 'Bill Date', 'Amount'],
            payload['transaction']['paid_bills_cash'],
            ['pv_number', 'partner', 'bill_number', 'bill_date', 'amount'],
            title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt,
            [payload['transaction']['paid_total']],
            total_label_colspan=4,
        )
        transaction_sheet.write(row, 0, 'E. Cash Movements', title_fmt)
        row += 1
        cash_headers = ['Branch', 'Opening', payload['cash_summary']['today_label'], 'Cash In', 'Cash Out', 'Closing Balance', 'Remark']
        transaction_sheet.write_row(row, 0, cash_headers, header_fmt)
        row += 1
        for cash_row in payload['transaction']['cash_movements']['rows']:
            transaction_sheet.write(row, 0, cash_row['label'], text_fmt)
            transaction_sheet.write_number(row, 1, cash_row['opening'], num_fmt)
            transaction_sheet.write_number(row, 2, cash_row['today_sales'], num_fmt)
            transaction_sheet.write_number(row, 3, cash_row['cash_in'], num_fmt)
            transaction_sheet.write_number(row, 4, cash_row['cash_out'], num_fmt)
            transaction_sheet.write_number(row, 5, cash_row['closing_balance'], num_fmt)
            transaction_sheet.write(row, 6, cash_row['remark'], text_fmt)
            row += 1
        movement_totals = payload['transaction']['cash_movements']['totals']
        transaction_sheet.write(row, 0, 'Total', total_text_fmt)
        transaction_sheet.write_number(row, 1, movement_totals['opening'], total_fmt)
        transaction_sheet.write_number(row, 2, movement_totals['today_sales'], total_fmt)
        transaction_sheet.write_number(row, 3, movement_totals['cash_in'], total_fmt)
        transaction_sheet.write_number(row, 4, movement_totals['cash_out'], total_fmt)
        transaction_sheet.write_number(row, 5, movement_totals['closing_balance'], total_fmt)
        transaction_sheet.write(row, 6, 'Opening + Cash In - Cash Out', total_text_fmt)
        row += 1
        row = self._write_excel_section(
            transaction_sheet, row, 'F. Daily Sales Report by Person',
            ['Sr.', 'Sales Person', 'No Payment Mode', 'Total'],
            payload['transaction']['sales_by_person'],
            ['sr', 'sales_person', 'no_payment_mode', 'total'],
            title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt,
            [payload['transaction']['sales_by_person_total']],
            total_label_colspan=3,
        )
        transaction_sheet.set_column(0, 6, 18)

        analysis_sheet = workbook.add_worksheet('Sales Analysis')
        analysis_sheet.freeze_panes(2, 1)
        analysis_sheet.write_row(0, 0, [
            'Dt.',
            'Daily Sales CM', 'Daily Sales LM', 'Daily Sales LY SMD', 'Daily Variance',
            'Avg CM', 'Avg LM', 'Avg LY SMD', 'Avg Variance',
            'Cum CM', 'Cum LM', 'Cum LY SMD',
        ], header_fmt)
        for row_index, analysis_row in enumerate(payload['analysis']['rows'], start=1):
            analysis_sheet.write(row_index, 0, analysis_row['dt'], text_fmt)
            analysis_sheet.write_number(row_index, 1, analysis_row['daily_sales']['cm'], num_fmt)
            analysis_sheet.write_number(row_index, 2, analysis_row['daily_sales']['lm'], num_fmt)
            analysis_sheet.write_number(row_index, 3, analysis_row['daily_sales']['ly_smd'], num_fmt)
            analysis_sheet.write_number(row_index, 4, analysis_row['daily_sales']['variance'], num_fmt)
            analysis_sheet.write_number(row_index, 5, analysis_row['average_sales']['cm'], num_fmt)
            analysis_sheet.write_number(row_index, 6, analysis_row['average_sales']['lm'], num_fmt)
            analysis_sheet.write_number(row_index, 7, analysis_row['average_sales']['ly_smd'], num_fmt)
            analysis_sheet.write_number(row_index, 8, analysis_row['average_sales']['variance'], num_fmt)
            analysis_sheet.write_number(row_index, 9, analysis_row['cumulative_sales']['cm'], num_fmt)
            analysis_sheet.write_number(row_index, 10, analysis_row['cumulative_sales']['lm'], num_fmt)
            analysis_sheet.write_number(row_index, 11, analysis_row['cumulative_sales']['ly_smd'], num_fmt)
        analysis_sheet.set_column(0, 11, 14)

        workbook.close()
        output.seek(0)
        self.write({
            'export_file': base64.b64encode(output.read()),
            'export_filename': 'daily_control_report_%s.xlsx' % fields.Date.to_string(self.base_date or self._default_base_date()),
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/?model=%s&id=%s&field=export_file&filename_field=export_filename&download=true' % (self._name, self.id),
            'target': 'self',
        }

    def _write_excel_section(self, sheet, row, title, headers, rows, keys, title_fmt, header_fmt, text_fmt, num_fmt, total_text_fmt, total_fmt, totals, total_label_colspan=1):
        sheet.write(row, 0, title, title_fmt)
        row += 1
        sheet.write_row(row, 0, headers, header_fmt)
        row += 1
        for data in rows:
            for col, key in enumerate(keys):
                value = data.get(key, '')
                if isinstance(value, (int, float)) and key not in ('sr', 'no_payment_mode'):
                    sheet.write_number(row, col, value, num_fmt)
                else:
                    sheet.write(row, col, value, text_fmt)
            row += 1
        sheet.merge_range(row, 0, row, total_label_colspan - 1, 'Total', total_text_fmt)
        for index, total in enumerate(totals, start=total_label_colspan):
            sheet.write_number(row, index, total, total_fmt)
        return row + 2

    def action_open_drilldown(self, options):
        self.ensure_one()
        options = options or {}
        model = options.get('model') or 'account.move'
        domain = options.get('domain') or []
        view_mode = options.get('view_mode') or 'list,form'
        return {
            'type': 'ir.actions.act_window',
            'name': options.get('title') or 'Drilldown',
            'res_model': model,
            'view_mode': view_mode,
            'target': 'current',
            'domain': domain,
        }

    def _build_report_payload(self):
        self.ensure_one()
        date_from, date_to = self._get_selected_range()
        company_ids = self._get_effective_company_ids()
        companies = self.env['res.company'].browse(company_ids)
        cash_summary = self.get_cash_summary(date_from, date_to, company_ids)
        summary = self.get_daily_transactions_summary(self.period_type, date_from, date_to, company_ids)
        transaction = self.get_day_transaction_report(self.period_type, date_from, date_to, company_ids)
        analysis = self.get_daily_sales_analysis(self.period_type, date_from, date_to, company_ids)
        return {
            'title': 'Daily Control Report',
            'period_type': self.period_type,
            'period_label': self._get_period_label(date_from, date_to),
            'date_from': date_from,
            'date_to': date_to,
            'cash_summary': cash_summary,
            'summary': summary,
            'transaction': transaction,
            'analysis': analysis,
            'company_names': ', '.join(companies.mapped('name')) or self.env.company.name,
            'branch_name': self.branch_id.name or '',
            'source_note': 'Sales use posted customer invoices. Bills use posted vendor bills. Cash received and cash payment use posted cash journal payments. Cash movement uses posted general-ledger lines of cash journals.',
            'chart_html': self._render_chart_preview(cash_summary, summary, analysis),
            'cash_summary_html': self._render_cash_summary_preview(cash_summary),
            'summary_html': self._render_summary_preview(summary),
            'transaction_html': self._render_transaction_preview(transaction),
            'analysis_html': self._render_analysis_preview(analysis),
        }

    def _get_selected_range(self):
        self.ensure_one()
        date_from = self.date_from or self.base_date or self._default_base_date()
        date_to = self.date_to or self.base_date or self._default_base_date()
        if date_from > date_to:
            date_from, date_to = date_to, date_from
        return date_from, date_to

    def _get_effective_company_ids(self):
        self.ensure_one()
        if self.branch_id:
            return [self.branch_id.id]
        return self.company_ids.ids or self.env.companies.ids or [self.env.company.id]

    def _get_period_label(self, date_from, date_to):
        if date_from == date_to:
            return date_from.strftime('%d %b %Y')
        return '%s to %s' % (date_from.strftime('%d %b %Y'), date_to.strftime('%d %b %Y'))

    def _date_range(self, date_from, date_to):
        current = date_from
        while current <= date_to:
            yield current
            current += timedelta(days=1)

    def _get_sales_move_domain(self, date_from, date_to, company_ids):
        return [
            ('state', '=', 'posted'),
            ('company_id', 'in', company_ids),
            ('move_type', '=', 'out_invoice'),
            ('invoice_date', '>=', date_from),
            ('invoice_date', '<=', date_to),
        ]

    def _get_bill_move_domain(self, date_from, date_to, company_ids):
        return [
            ('state', '=', 'posted'),
            ('company_id', 'in', company_ids),
            ('move_type', '=', 'in_invoice'),
            ('invoice_date', '>=', date_from),
            ('invoice_date', '<=', date_to),
        ]

    def _get_cash_payment_domain(self, date_from, date_to, company_ids, payment_type=False):
        domain = [
            ('state', 'in', ('in_process', 'paid')),
            ('company_id', 'in', company_ids),
            ('journal_id.type', '=', 'cash'),
            ('date', '>=', date_from),
            ('date', '<=', date_to),
        ]
        if payment_type:
            domain.append(('payment_type', '=', payment_type))
        return domain

    def get_daily_transactions_summary(self, period_type, date_from, date_to, company_ids):
        rows_map = OrderedDict()
        for row_date in self._date_range(date_from, date_to):
            rows_map[row_date] = {
                'date': row_date,
                'sales': 0.0,
                'bills': 0.0,
                'cash_received': 0.0,
                'cash_payment': 0.0,
            }

        sales_moves = self.env['account.move'].search(self._get_sales_move_domain(date_from, date_to, company_ids))
        bill_moves = self.env['account.move'].search(self._get_bill_move_domain(date_from, date_to, company_ids))
        inbound_payments = self.env['account.payment'].search(self._get_cash_payment_domain(date_from, date_to, company_ids, 'inbound'))
        outbound_payments = self.env['account.payment'].search(self._get_cash_payment_domain(date_from, date_to, company_ids, 'outbound'))

        for move in sales_moves:
            rows_map.setdefault(move.invoice_date, {'date': move.invoice_date, 'sales': 0.0, 'bills': 0.0, 'cash_received': 0.0, 'cash_payment': 0.0})
            rows_map[move.invoice_date]['sales'] += move.amount_total
        for move in bill_moves:
            rows_map.setdefault(move.invoice_date, {'date': move.invoice_date, 'sales': 0.0, 'bills': 0.0, 'cash_received': 0.0, 'cash_payment': 0.0})
            rows_map[move.invoice_date]['bills'] += move.amount_total
        for payment in inbound_payments:
            rows_map.setdefault(payment.date, {'date': payment.date, 'sales': 0.0, 'bills': 0.0, 'cash_received': 0.0, 'cash_payment': 0.0})
            rows_map[payment.date]['cash_received'] += payment.amount
        for payment in outbound_payments:
            rows_map.setdefault(payment.date, {'date': payment.date, 'sales': 0.0, 'bills': 0.0, 'cash_received': 0.0, 'cash_payment': 0.0})
            rows_map[payment.date]['cash_payment'] += payment.amount

        totals = {'sales': 0.0, 'bills': 0.0, 'sale_diff': 0.0, 'cash_received': 0.0, 'cash_payment': 0.0, 'payment_diff': 0.0}
        rows = []
        for row_date in sorted(rows_map):
            values = rows_map[row_date]
            row = {
                'date': row_date,
                'sales': values['sales'],
                'bills': values['bills'],
                'sale_diff': values['sales'] - values['bills'],
                'cash_received': values['cash_received'],
                'cash_payment': values['cash_payment'],
                'payment_diff': values['cash_received'] - values['cash_payment'],
            }
            row['links'] = {
                'sales': self._build_list_link('account.move', self._get_sales_move_domain(row_date, row_date, company_ids), 'Sales %s' % row_date),
                'bills': self._build_list_link('account.move', self._get_bill_move_domain(row_date, row_date, company_ids), 'Bills %s' % row_date),
                'sale_diff': self._build_list_link('account.move', [
                    ('state', '=', 'posted'),
                    ('company_id', 'in', company_ids),
                    ('move_type', 'in', ['out_invoice', 'in_invoice']),
                    ('invoice_date', '=', row_date),
                ], 'Sales vs Bills %s' % row_date),
                'cash_received': self._build_list_link('account.payment', self._get_cash_payment_domain(row_date, row_date, company_ids, 'inbound'), 'Cash Received %s' % row_date),
                'cash_payment': self._build_list_link('account.payment', self._get_cash_payment_domain(row_date, row_date, company_ids, 'outbound'), 'Cash Payment %s' % row_date),
                'payment_diff': self._build_list_link('account.payment', [
                    ('state', 'in', ('in_process', 'paid')),
                    ('company_id', 'in', company_ids),
                    ('journal_id.type', '=', 'cash'),
                    ('date', '=', row_date),
                ], 'Cash Movements %s' % row_date),
            }
            rows.append(row)
            for key in totals:
                totals[key] += row[key]

        totals['links'] = {
            'sales': self._build_list_link('account.move', self._get_sales_move_domain(date_from, date_to, company_ids), 'Sales %s' % self._get_period_label(date_from, date_to)),
            'bills': self._build_list_link('account.move', self._get_bill_move_domain(date_from, date_to, company_ids), 'Bills %s' % self._get_period_label(date_from, date_to)),
            'sale_diff': self._build_list_link('account.move', [
                ('state', '=', 'posted'),
                ('company_id', 'in', company_ids),
                ('move_type', 'in', ['out_invoice', 'in_invoice']),
                ('invoice_date', '>=', date_from),
                ('invoice_date', '<=', date_to),
            ], 'Sales vs Bills %s' % self._get_period_label(date_from, date_to)),
            'cash_received': self._build_list_link('account.payment', self._get_cash_payment_domain(date_from, date_to, company_ids, 'inbound'), 'Cash Received %s' % self._get_period_label(date_from, date_to)),
            'cash_payment': self._build_list_link('account.payment', self._get_cash_payment_domain(date_from, date_to, company_ids, 'outbound'), 'Cash Payment %s' % self._get_period_label(date_from, date_to)),
            'payment_diff': self._build_list_link('account.payment', [
                ('state', 'in', ('in_process', 'paid')),
                ('company_id', 'in', company_ids),
                ('journal_id.type', '=', 'cash'),
                ('date', '>=', date_from),
                ('date', '<=', date_to),
            ], 'Cash Movements %s' % self._get_period_label(date_from, date_to)),
        }
        return {'period_type': period_type, 'rows': rows, 'totals': totals}

    def get_day_transaction_report(self, period_type, date_from, date_to, company_ids):
        invoices = self.env['account.move'].search(self._get_sales_move_domain(date_from, date_to, company_ids)).sorted(key=lambda move: (move.invoice_date or fields.Date.today(), move.name or ''))
        bills = self.env['account.move'].search(self._get_bill_move_domain(date_from, date_to, company_ids)).sorted(key=lambda move: (move.invoice_date or fields.Date.today(), move.name or ''))
        inbound_payments = self.env['account.payment'].search(self._get_cash_payment_domain(date_from, date_to, company_ids, 'inbound')).sorted(key=lambda rec: (rec.date or fields.Date.today(), rec.name or ''))
        outbound_payments = self.env['account.payment'].search(self._get_cash_payment_domain(date_from, date_to, company_ids, 'outbound')).sorted(key=lambda rec: (rec.date or fields.Date.today(), rec.name or ''))

        invoice_rows = []
        for move in invoices:
            form_link = self._build_form_link('account.move', move.id)
            invoice_rows.append({
                'id': move.id,
                'number': move.name or move.ref or '',
                'number_link': form_link,
                'partner': move.partner_id.name or '',
                'payment_status': move.payment_state or '',
                'sales_man': move.invoice_user_id.name or '',
                'payment_term': move.invoice_payment_term_id.name or self._display_date(move.invoice_date_due),
                'amount_incl_tax': move.amount_total,
                'amount_link': form_link,
                'due_amount': move.amount_residual,
                'due_link': form_link,
            })
        bill_rows = []
        for move in bills:
            form_link = self._build_form_link('account.move', move.id)
            bill_rows.append({
                'id': move.id,
                'number': move.name or move.ref or '',
                'number_link': form_link,
                'partner': move.partner_id.name or '',
                'payment_status': move.payment_state or '',
                'payment_term': move.invoice_payment_term_id.name or self._display_date(move.invoice_date_due),
                'bill_date': self._display_date(move.invoice_date),
                'amount_incl_tax': move.amount_total,
                'amount_link': form_link,
                'due_amount': move.amount_residual,
                'due_link': form_link,
            })

        received_rows = []
        for payment in inbound_payments:
            linked_sales = getattr(payment, 'reconciled_invoice_ids', self.env['account.move']).filtered(lambda move: move.move_type == 'out_invoice')
            invoice_form_link = self._build_form_link('account.move', linked_sales[:1].id) if linked_sales[:1] else ''
            received_rows.append({
                'id': payment.id,
                'rv_number': payment.name or payment.ref or '',
                'rv_link': self._build_form_link('account.payment', payment.id),
                'partner': payment.partner_id.name or '',
                'invoice_number': ', '.join(linked_sales.mapped('name')) or payment.ref or '',
                'invoice_link': invoice_form_link,
                'invoice_date': self._display_date(linked_sales[:1].invoice_date) if linked_sales[:1] else '',
                'journal': payment.journal_id.name or '',
                'memo': payment.ref or '',
                'amount': payment.amount,
                'amount_link': self._build_form_link('account.payment', payment.id),
            })

        paid_rows = []
        for payment in outbound_payments:
            linked_bills = getattr(payment, 'reconciled_bill_ids', self.env['account.move']).filtered(lambda move: move.move_type == 'in_invoice')
            bill_form_link = self._build_form_link('account.move', linked_bills[:1].id) if linked_bills[:1] else ''
            paid_rows.append({
                'id': payment.id,
                'pv_number': payment.name or payment.ref or '',
                'pv_link': self._build_form_link('account.payment', payment.id),
                'partner': payment.partner_id.name or '',
                'bill_number': ', '.join(linked_bills.mapped('name')) or payment.ref or '',
                'bill_link': bill_form_link,
                'bill_date': self._display_date(linked_bills[:1].invoice_date) if linked_bills[:1] else '',
                'journal': payment.journal_id.name or '',
                'memo': payment.ref or '',
                'amount': payment.amount,
                'amount_link': self._build_form_link('account.payment', payment.id),
            })

        cash_summary = self.get_cash_summary(date_from, date_to, company_ids)
        cash_movement = self._get_cash_movement_data(cash_summary)
        sales_by_person = self._get_sales_by_person(invoices, date_from, date_to, company_ids)
        invoice_total = sum(row['amount_incl_tax'] for row in invoice_rows)
        invoice_due_total = sum(row['due_amount'] for row in invoice_rows)
        bill_total = sum(row['amount_incl_tax'] for row in bill_rows)
        bill_due_total = sum(row['due_amount'] for row in bill_rows)
        received_total = sum(row['amount'] for row in received_rows)
        paid_total = sum(row['amount'] for row in paid_rows)
        return {
            'title': 'Day Transaction Report',
            'period_type': period_type,
            'period_label': self._get_period_label(date_from, date_to),
            'invoices': invoice_rows,
            'invoice_total': invoice_total,
            'invoice_due_total': invoice_due_total,
            'invoice_total_link': self._build_list_link('account.move', self._get_sales_move_domain(date_from, date_to, company_ids), 'Invoices'),
            'invoice_due_total_link': self._build_list_link('account.move', self._get_sales_move_domain(date_from, date_to, company_ids), 'Invoice Due Amount'),
            'received_money_cash': received_rows,
            'received_total': received_total,
            'received_total_link': self._build_list_link('account.payment', self._get_cash_payment_domain(date_from, date_to, company_ids, 'inbound'), 'Received Cash'),
            'bills': bill_rows,
            'bill_total': bill_total,
            'bill_due_total': bill_due_total,
            'bill_total_link': self._build_list_link('account.move', self._get_bill_move_domain(date_from, date_to, company_ids), 'Bills'),
            'bill_due_total_link': self._build_list_link('account.move', self._get_bill_move_domain(date_from, date_to, company_ids), 'Bill Due Amount'),
            'paid_bills_cash': paid_rows,
            'paid_total': paid_total,
            'paid_total_link': self._build_list_link('account.payment', self._get_cash_payment_domain(date_from, date_to, company_ids, 'outbound'), 'Paid Bills Cash'),
            'cash_movements': cash_movement,
            'sales_by_person': sales_by_person['rows'],
            'sales_by_person_total': sales_by_person['total'],
            'sales_by_person_total_link': sales_by_person['total_link'],
        }

    def get_cash_summary(self, date_from, date_to, company_ids):
        anchor_date = self.base_date or date_to or date_from or self._default_base_date()
        return self._build_cash_summary_data(date_from, date_to, company_ids, anchor_date)

    def _build_cash_summary_data(self, date_from, date_to, company_ids, anchor_date):
        companies = self.env['res.company'].browse(company_ids).sorted(lambda company: company.name or '')
        total_cash_account_ids = self.env['account.journal'].search([
            ('type', '=', 'cash'),
            ('company_id', 'in', company_ids),
            ('default_account_id', '!=', False),
        ]).mapped('default_account_id').ids
        rows = []
        totals = {
            'opening': 0.0,
            'today_sales': 0.0,
            'cash_in': 0.0,
            'cash_out': 0.0,
            'closing_balance': 0.0,
        }
        for company in companies:
            cash_metrics = self._get_company_cash_metrics(company, date_from, date_to)
            sales_domain = self._get_sales_move_domain(anchor_date, anchor_date, [company.id])
            today_sales = sum(self.env['account.move'].search(sales_domain).mapped('amount_total'))
            rows.append({
                'branch_name': company.name or '',
                'opening': cash_metrics['opening'],
                'today_sales': today_sales,
                'cash_in': cash_metrics['cash_in'],
                'cash_out': cash_metrics['cash_out'],
                'closing_balance': cash_metrics['closing_balance'],
                'links': {
                    'opening': cash_metrics['links']['opening'],
                    'today_sales': self._build_list_link('account.move', sales_domain, 'Today Sales %s' % (company.name or '')),
                    'cash_in': cash_metrics['links']['cash_in'],
                    'cash_out': cash_metrics['links']['cash_out'],
                    'closing_balance': cash_metrics['links']['closing_balance'],
                },
            })
        for row in rows:
            totals['opening'] += row['opening']
            totals['today_sales'] += row['today_sales']
            totals['cash_in'] += row['cash_in']
            totals['cash_out'] += row['cash_out']
            totals['closing_balance'] += row['closing_balance']
        totals['links'] = {
            'opening': self._build_list_link('account.move.line', [
                ('account_id', 'in', total_cash_account_ids),
                ('company_id', 'in', company_ids),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
                ('date', '<', date_from),
            ], 'Opening Cash Total'),
            'today_sales': self._build_list_link('account.move', self._get_sales_move_domain(anchor_date, anchor_date, company_ids), 'Today Sales Total'),
            'cash_in': self._build_list_link('account.move.line', [
                ('account_id', 'in', total_cash_account_ids),
                ('company_id', 'in', company_ids),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
                ('date', '>=', date_from),
                ('date', '<=', date_to),
                ('debit', '>', 0.0),
            ], 'Cash In Total'),
            'cash_out': self._build_list_link('account.move.line', [
                ('account_id', 'in', total_cash_account_ids),
                ('company_id', 'in', company_ids),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
                ('date', '>=', date_from),
                ('date', '<=', date_to),
                ('credit', '>', 0.0),
            ], 'Cash Out Total'),
            'closing_balance': self._build_list_link('account.move.line', [
                ('account_id', 'in', total_cash_account_ids),
                ('company_id', 'in', company_ids),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
                ('date', '<=', date_to),
            ], 'Closing Cash Total'),
        }
        return {
            'today_label': 'Today (%s)' % anchor_date.strftime('%d %b %Y'),
            'rows': rows,
            'totals': totals,
        }

    def _get_company_cash_metrics(self, company, date_from, date_to):
        journals = self.env['account.journal'].search([
            ('type', '=', 'cash'),
            ('company_id', '=', company.id),
            ('default_account_id', '!=', False),
        ])
        account_ids = journals.mapped('default_account_id').ids
        if not account_ids:
            return {
                'opening': 0.0,
                'cash_in': 0.0,
                'cash_out': 0.0,
                'closing_balance': 0.0,
                'links': {
                    'opening': '',
                    'cash_in': '',
                    'cash_out': '',
                    'closing_balance': '',
                },
            }
        opening_domain = [
            ('account_id', 'in', account_ids),
            ('company_id', '=', company.id),
            ('display_type', '=', 'product'),
            ('parent_state', '=', 'posted'),
            ('date', '<', date_from),
        ]
        period_domain = [
            ('account_id', 'in', account_ids),
            ('company_id', '=', company.id),
            ('display_type', '=', 'product'),
            ('parent_state', '=', 'posted'),
            ('date', '>=', date_from),
            ('date', '<=', date_to),
        ]
        closing_domain = [
            ('account_id', 'in', account_ids),
            ('company_id', '=', company.id),
            ('display_type', '=', 'product'),
            ('parent_state', '=', 'posted'),
            ('date', '<=', date_to),
        ]
        opening = sum(self.env['account.move.line'].search(opening_domain).mapped('balance'))
        period_lines = self.env['account.move.line'].search(period_domain)
        cash_in = sum(period_lines.filtered(lambda line: line.debit > 0.0).mapped('debit'))
        cash_out = sum(period_lines.filtered(lambda line: line.credit > 0.0).mapped('credit'))
        closing_balance = opening + cash_in - cash_out
        return {
            'opening': opening,
            'cash_in': cash_in,
            'cash_out': cash_out,
            'closing_balance': closing_balance,
            'links': {
                'opening': self._build_list_link('account.move.line', opening_domain, 'Opening Cash %s' % (company.name or '')),
                'cash_in': self._build_list_link('account.move.line', period_domain + [('debit', '>', 0.0)], 'Cash In %s' % (company.name or '')),
                'cash_out': self._build_list_link('account.move.line', period_domain + [('credit', '>', 0.0)], 'Cash Out %s' % (company.name or '')),
                'closing_balance': self._build_list_link('account.move.line', closing_domain, 'Closing Cash %s' % (company.name or '')),
            },
        }

    def _get_cash_movement_data(self, cash_summary):
        rows = []
        for row in cash_summary['rows']:
            rows.append({
                'label': row['branch_name'],
                'opening': row['opening'],
                'today_sales': row['today_sales'],
                'cash_in': row['cash_in'],
                'cash_out': row['cash_out'],
                'closing_balance': row['closing_balance'],
                'remark': 'Opening + Cash In - Cash Out',
                'links': row['links'],
            })
        return {
            'rows': rows,
            'totals': {
                'opening': cash_summary['totals']['opening'],
                'today_sales': cash_summary['totals']['today_sales'],
                'cash_in': cash_summary['totals']['cash_in'],
                'cash_out': cash_summary['totals']['cash_out'],
                'closing_balance': cash_summary['totals']['closing_balance'],
                'links': cash_summary['totals']['links'],
            },
        }

    def _get_sales_by_person(self, invoices, date_from, date_to, company_ids):
        grouped = OrderedDict()
        for move in invoices:
            salesperson = move.invoice_user_id
            key = salesperson.id or 0
            values = grouped.setdefault(key, {
                'sales_person': salesperson.name or 'Unassigned',
                'invoice_count': 0,
                'total': 0.0,
                'domain': self._get_sales_move_domain(date_from, date_to, company_ids) + ([('invoice_user_id', '=', salesperson.id)] if salesperson else [('invoice_user_id', '=', False)]),
            })
            values['invoice_count'] += 1
            values['total'] += move.amount_total
        rows = []
        total = 0.0
        for index, values in enumerate(grouped.values(), start=1):
            link = self._build_list_link('account.move', values['domain'], 'Sales %s' % values['sales_person'])
            rows.append({
                'sr': index,
                'sales_person': values['sales_person'],
                'sales_person_link': link,
                'no_payment_mode': values['invoice_count'],
                'count_link': link,
                'total': values['total'],
                'total_link': link,
            })
            total += values['total']
        return {
            'rows': rows,
            'total': total,
            'total_link': self._build_list_link('account.move', self._get_sales_move_domain(date_from, date_to, company_ids), 'Sales By Person'),
        }

    def get_daily_sales_analysis(self, period_type, date_from, date_to, company_ids):
        today = fields.Date.context_today(self)
        analysis_end = min(date_to, today)
        current_start = analysis_end.replace(day=1)
        last_month_start = current_start - relativedelta(months=1)
        ly_smd_start = last_month_start - relativedelta(years=1)
        sales_start = ly_smd_start

        sales_moves = self.env['account.move'].search(self._get_sales_move_domain(sales_start, analysis_end, company_ids))
        sales_map = OrderedDict()
        for move in sales_moves:
            sales_map[move.invoice_date] = sales_map.get(move.invoice_date, 0.0) + move.amount_total

        rows = []
        for current_date in self._date_range(current_start, analysis_end):
            day_number = current_date.day
            lm_date = self._same_day_cutoff(last_month_start, day_number)
            ly_smd_date = self._same_day_cutoff(ly_smd_start, day_number)
            cm_daily = sales_map.get(current_date, 0.0)
            lm_daily = sales_map.get(lm_date, 0.0)
            ly_smd_daily = sales_map.get(ly_smd_date, 0.0)
            cm_cum = self._sum_map_range(sales_map, current_start, current_date)
            lm_cum = self._sum_map_range(sales_map, last_month_start, lm_date)
            ly_smd_cum = self._sum_map_range(sales_map, ly_smd_start, ly_smd_date)
            cm_avg = cm_cum / day_number if day_number else 0.0
            lm_avg = lm_cum / day_number if day_number else 0.0
            ly_smd_avg = ly_smd_cum / day_number if day_number else 0.0
            rows.append({
                'dt': current_date.strftime('%d'),
                'daily_sales': {
                    'cm': cm_daily,
                    'lm': lm_daily,
                    'ly_smd': ly_smd_daily,
                    'variance': cm_daily - lm_daily,
                    'cm_link': self._build_list_link('account.move', self._get_sales_move_domain(current_date, current_date, company_ids), 'CM Daily %s' % current_date),
                    'lm_link': self._build_list_link('account.move', self._get_sales_move_domain(lm_date, lm_date, company_ids), 'LM Daily %s' % lm_date),
                    'ly_smd_link': self._build_list_link('account.move', self._get_sales_move_domain(ly_smd_date, ly_smd_date, company_ids), 'LY SMD Daily %s' % ly_smd_date),
                    'variance_link': self._build_list_link('account.move', self._get_sales_move_domain(lm_date, current_date, company_ids), 'Daily Sales Comparison %s' % current_date),
                },
                'average_sales': {
                    'cm': cm_avg,
                    'lm': lm_avg,
                    'ly_smd': ly_smd_avg,
                    'variance': cm_avg - ly_smd_avg,
                    'cm_link': self._build_list_link('account.move', self._get_sales_move_domain(current_start, current_date, company_ids), 'CM Average %s' % current_date),
                    'lm_link': self._build_list_link('account.move', self._get_sales_move_domain(last_month_start, lm_date, company_ids), 'LM Average %s' % current_date),
                    'ly_smd_link': self._build_list_link('account.move', self._get_sales_move_domain(ly_smd_start, ly_smd_date, company_ids), 'LY SMD Average %s' % current_date),
                    'variance_link': self._build_list_link('account.move', self._get_sales_move_domain(ly_smd_start, current_date, company_ids), 'Average Comparison %s' % current_date),
                },
                'cumulative_sales': {
                    'cm': cm_cum,
                    'lm': lm_cum,
                    'ly_smd': ly_smd_cum,
                    'cm_link': self._build_list_link('account.move', self._get_sales_move_domain(current_start, current_date, company_ids), 'CM Cumulative %s' % current_date),
                    'lm_link': self._build_list_link('account.move', self._get_sales_move_domain(last_month_start, lm_date, company_ids), 'LM Cumulative %s' % current_date),
                    'ly_smd_link': self._build_list_link('account.move', self._get_sales_move_domain(ly_smd_start, ly_smd_date, company_ids), 'LY SMD Cumulative %s' % current_date),
                },
            })
        return {
            'rows': rows,
            'current_start': current_start,
            'analysis_end': analysis_end,
        }

    def _same_day_cutoff(self, month_start, day_number):
        last_day = calendar.monthrange(month_start.year, month_start.month)[1]
        return month_start.replace(day=min(day_number, last_day))

    def _sum_map_range(self, sales_map, start_date, end_date):
        total = 0.0
        for row_date in self._date_range(start_date, end_date):
            total += sales_map.get(row_date, 0.0)
        return total

    def _build_list_link(self, model, domain, title):
        cids = ','.join(str(company_id) for company_id in self._get_effective_company_ids())
        return '/web#model=%s&view_type=list&cids=%s&domain=%s&name=%s' % (
            quote(model, safe=''),
            quote(cids, safe=','),
            quote(json.dumps(domain, default=str)),
            quote(title),
        )

    def _build_form_link(self, model, record_id):
        if not record_id:
            return ''
        cids = ','.join(str(company_id) for company_id in self._get_effective_company_ids())
        return '/web#id=%s&model=%s&view_type=form&cids=%s' % (
            record_id,
            quote(model, safe=''),
            quote(cids, safe=','),
        )

    def _render_chart_preview(self, cash_summary, summary, analysis):
        labels = [row['date'].strftime('%d %b') for row in summary['rows']]
        sales_values = [row['sales'] for row in summary['rows']]
        bill_values = [row['bills'] for row in summary['rows']]
        cash_values = [row['cash_received'] - row['cash_payment'] for row in summary['rows']]
        cumulative_values = [row['cumulative_sales']['cm'] for row in analysis['rows']]
        totals = cash_summary['totals']
        return """
        <div class="dc_preview dc_preview_shell">
            %s
            <div class="dc_hero">
                <div>
                    <div class="dc_eyebrow">Control Centre</div>
                    <div class="dc_title">Daily Report Dashboard</div>
                    <div class="dc_subtitle">A high-contrast snapshot of cash, billing, and sales movement across the selected range.</div>
                </div>
                <div class="dc_badge">%s</div>
            </div>
            <div class="dc_cards">
                %s
                %s
                %s
                %s
                %s
            </div>
            <div class="dc_chart_grid">
                %s
                %s
                %s
            </div>
        </div>
        """ % (
            self._preview_style(),
            escape(cash_summary['today_label']),
            self._render_metric_card('Sales', summary['totals']['sales'], 'Posted customer invoices', 'dc_tone_coral', 'fa-line-chart'),
            self._render_metric_card('Bills', summary['totals']['bills'], 'Posted vendor bills', 'dc_tone_ink', 'fa-file-text-o'),
            self._render_metric_card('Cash Received', summary['totals']['cash_received'], 'Cash inbound', 'dc_tone_green', 'fa-arrow-down'),
            self._render_metric_card('Cash Payment', summary['totals']['cash_payment'], 'Cash outbound', 'dc_tone_gold', 'fa-arrow-up'),
            self._render_metric_card('Closing Cash', totals['closing_balance'], 'Net cash across branches', 'dc_tone_blue', 'fa-bank'),
            self._render_svg_chart('Sales vs Bills', labels, [('Sales', sales_values, '#d46842'), ('Bills', bill_values, '#355070')]),
            self._render_svg_chart('Net Cash', labels, [('Net Cash', cash_values, '#2a9d8f')]),
            self._render_svg_chart('CM Cumulative Sales', [row['dt'] for row in analysis['rows']], [('CM Cumulative', cumulative_values, '#8f5bd8')]),
        )

    def _render_svg_chart(self, title, labels, series_list):
        if not labels:
            return "<div class='dc_chart'><div class='dc_chart_title'>%s</div><p class='dc_empty_note'>No data.</p></div>" % escape(title)
        width = 320.0
        height = 150.0
        left = 30.0
        bottom = 20.0
        top = 10.0
        plot_width = width - left - 10.0
        plot_height = height - top - bottom
        all_values = [value for _, values, _ in series_list for value in values]
        max_value = max(all_values) if all_values else 0.0
        max_value = max_value or 1.0
        paths = []
        for _, values, color in series_list:
            points = []
            for index, value in enumerate(values):
                x = left + (plot_width * index / max(len(values) - 1, 1))
                y = top + plot_height - ((value / max_value) * plot_height)
                points.append('%.1f,%.1f' % (x, y))
            paths.append("<polyline fill='none' stroke='%s' stroke-width='2' points='%s'/>" % (color, ' '.join(points)))
        label_nodes = []
        for index, label in enumerate(labels[:8]):
            x = left + (plot_width * index / max(min(len(labels), 8) - 1, 1))
            label_nodes.append("<text x='%.1f' y='145' text-anchor='middle' class='dc_axis'>%s</text>" % (x, escape(label)))
        legend = ''.join(
            "<span style='display:inline-block;margin-right:10px;font-size:11px;color:#5d6b7c'><span style='display:inline-block;width:10px;height:10px;background:%s;border-radius:999px;margin-right:4px'></span>%s</span>" % (color, escape(name))
            for name, _, color in series_list
        )
        return """
        <div class='dc_chart'>
            <div class='dc_chart_title'>%s</div>
            <div class='dc_chart_legend'>%s</div>
            <svg viewBox='0 0 320 150' width='100%%' height='150'>
                <line x1='30' y1='130' x2='310' y2='130' stroke='#d8dee8' stroke-width='1'/>
                <line x1='30' y1='10' x2='30' y2='130' stroke='#d8dee8' stroke-width='1'/>
                %s
                %s
            </svg>
        </div>
        """ % (escape(title), legend, ''.join(paths), ''.join(label_nodes))

    def _render_cash_summary_preview(self, cash_summary):
        row_html = ''.join(
            "<tr><td class='dc_branch'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td></tr>" % (
                escape(row['branch_name']),
                self._link_amount(row['opening'], row['links']['opening']),
                self._link_amount(row['today_sales'], row['links']['today_sales']),
                self._link_amount(row['cash_in'], row['links']['cash_in']),
                self._link_amount(row['cash_out'], row['links']['cash_out']),
                self._link_amount(row['closing_balance'], row['links']['closing_balance']),
            )
            for row in cash_summary['rows']
        )
        totals = cash_summary['totals']
        return """
        <div class="dc_preview dc_preview_shell">
            %s
            <div class="dc_card dc_card_spaced">
                <div class="dc_card_head">
                    <h2>Cash Summary Report</h2>
                    <span class="dc_card_suffix">%s</span>
                </div>
                <div class="dc_scroll">
                    <table class="dc_table">
                        <thead>
                            <tr>
                                <th>Branch Name</th>
                                <th class="dc_num">Opening</th>
                                <th class="dc_num">%s</th>
                                <th class="dc_num">Cash In</th>
                                <th class="dc_num">Cash Out</th>
                                <th class="dc_num">Closing Balance</th>
                            </tr>
                        </thead>
                        <tbody>
                            %s
                            <tr class="dc_total_row">
                                <td>Total</td>
                                <td class="dc_num">%s</td>
                                <td class="dc_num">%s</td>
                                <td class="dc_num">%s</td>
                                <td class="dc_num">%s</td>
                                <td class="dc_num">%s</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        """ % (
            self._preview_style(),
            escape(cash_summary['today_label']),
            escape(cash_summary['today_label']),
            row_html or "<tr><td colspan='6' class='dc_empty_note'>No cash data found for the selected range.</td></tr>",
            self._link_amount(totals['opening'], totals['links']['opening']),
            self._link_amount(totals['today_sales'], totals['links']['today_sales']),
            self._link_amount(totals['cash_in'], totals['links']['cash_in']),
            self._link_amount(totals['cash_out'], totals['links']['cash_out']),
            self._link_amount(totals['closing_balance'], totals['links']['closing_balance']),
        )

    def _render_summary_preview(self, summary):
        row_html = ''.join(
            "<tr><td>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num dc_diff'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num dc_diff'>%s</td></tr>" % (
                escape(row['date'].strftime('%d %b %Y')),
                self._link_amount(row['sales'], row['links']['sales']),
                self._link_amount(row['bills'], row['links']['bills']),
                self._link_amount(row['sale_diff'], row['links']['sale_diff']),
                self._link_amount(row['cash_received'], row['links']['cash_received']),
                self._link_amount(row['cash_payment'], row['links']['cash_payment']),
                self._link_amount(row['payment_diff'], row['links']['payment_diff']),
            ) for row in summary['rows']
        )
        totals = summary['totals']
        return """
        <div class="dc_preview dc_preview_shell">
            %s
            <div class="dc_card dc_card_spaced">
                <div class="dc_card_head">
                    <h2>Daily Transactions Summary</h2>
                    <span class="dc_card_suffix">Sales, bills, and cash deltas by date</span>
                </div>
                <div class="dc_scroll">
                    <table class="dc_table">
                    <thead>
                        <tr><th>Date</th><th>Sales</th><th>Bills</th><th>Sale Diff</th><th>Cash Received</th><th>Cash Payment</th><th>Payment Diff</th></tr>
                    </thead>
                    <tbody>
                        %s
                        <tr class="dc_total_row">
                            <td>Total</td>
                            <td class="dc_num">%s</td>
                            <td class="dc_num">%s</td>
                            <td class="dc_num">%s</td>
                            <td class="dc_num">%s</td>
                            <td class="dc_num">%s</td>
                            <td class="dc_num">%s</td>
                        </tr>
                    </tbody>
                </table>
                </div>
            </div>
        </div>
        """ % (
            self._preview_style(),
            row_html,
            self._link_amount(totals['sales'], totals['links']['sales']),
            self._link_amount(totals['bills'], totals['links']['bills']),
            self._link_amount(totals['sale_diff'], totals['links']['sale_diff']),
            self._link_amount(totals['cash_received'], totals['links']['cash_received']),
            self._link_amount(totals['cash_payment'], totals['links']['cash_payment']),
            self._link_amount(totals['payment_diff'], totals['links']['payment_diff']),
        )

    def _render_transaction_preview(self, transaction):
        return """
        <div class="dc_preview dc_preview_shell">
            %s
            <div class="dc_card dc_card_spaced">
                <div class="dc_card_head">
                    <h2>Day Transaction Report</h2>
                    <span class="dc_card_suffix">%s</span>
                </div>
                <div class="dc_toggle_toolbar">
                    <span class="dc_toggle_note">Use the toggles below to collapse or expand each section.</span>
                </div>
                <div class="dc_scroll dc_scroll_tall">
                %s
                %s
                %s
                %s
                %s
                %s
                </div>
            </div>
        </div>
        """ % (
            self._preview_style(),
            escape(transaction['period_label']),
            self._render_toggle_section(self._render_transaction_table(
                'A. Invoices',
                ['Invoice Number', 'Partner', 'Payment Status', 'Sales Man', 'Payment Term', 'Amount Incl. Tax', 'Due Amount'],
                transaction['invoices'],
                lambda row: [
                    self._link_text(row['number'], row['number_link']),
                    escape(row['partner']),
                    escape(row['payment_status']),
                    escape(row['sales_man']),
                    escape(row['payment_term']),
                    self._link_amount(row['amount_incl_tax'], row['amount_link']),
                    self._link_amount(row['due_amount'], row['due_link']),
                ],
                [("Total", 5), self._link_amount(transaction['invoice_total'], transaction['invoice_total_link']), self._link_amount(transaction['invoice_due_total'], transaction['invoice_due_total_link'])],
                numeric_columns=[5, 6],
            )),
            self._render_toggle_section(self._render_transaction_table(
                'B. Received Money Cash',
                ['RV Number', 'Partner', 'Invoice Number', 'Invoice Date', 'Journal', 'Memo', 'Amount'],
                transaction['received_money_cash'],
                lambda row: [
                    self._link_text(row['rv_number'], row['rv_link']),
                    escape(row['partner']),
                    self._link_text(row['invoice_number'], row['invoice_link']) if row['invoice_link'] else escape(row['invoice_number']),
                    escape(row['invoice_date']),
                    escape(row['journal']),
                    escape(row['memo']),
                    self._link_amount(row['amount'], row['amount_link']),
                ],
                [("Total", 6), self._link_amount(transaction['received_total'], transaction['received_total_link'])],
                numeric_columns=[6],
            )),
            self._render_toggle_section(self._render_transaction_table(
                'C. Bills',
                ['Bill Number', 'Partner', 'Payment Status', 'Payment Term', 'Bill Date', 'Amount Incl. Tax', 'Due Amount'],
                transaction['bills'],
                lambda row: [
                    self._link_text(row['number'], row['number_link']),
                    escape(row['partner']),
                    escape(row['payment_status']),
                    escape(row['payment_term']),
                    escape(row['bill_date']),
                    self._link_amount(row['amount_incl_tax'], row['amount_link']),
                    self._link_amount(row['due_amount'], row['due_link']),
                ],
                [("Total", 5), self._link_amount(transaction['bill_total'], transaction['bill_total_link']), self._link_amount(transaction['bill_due_total'], transaction['bill_due_total_link'])],
                numeric_columns=[5, 6],
            )),
            self._render_toggle_section(self._render_transaction_table(
                'D. Paid Bills Cash',
                ['PV Number', 'Partner', 'Bill Number', 'Bill Date', 'Journal', 'Memo', 'Amount'],
                transaction['paid_bills_cash'],
                lambda row: [
                    self._link_text(row['pv_number'], row['pv_link']),
                    escape(row['partner']),
                    self._link_text(row['bill_number'], row['bill_link']) if row['bill_link'] else escape(row['bill_number']),
                    escape(row['bill_date']),
                    escape(row['journal']),
                    escape(row['memo']),
                    self._link_amount(row['amount'], row['amount_link']),
                ],
                [("Total", 6), self._link_amount(transaction['paid_total'], transaction['paid_total_link'])],
                numeric_columns=[6],
            )),
            self._render_toggle_section(self._render_cash_movement_preview(transaction['cash_movements'])),
            self._render_toggle_section(self._render_transaction_table(
                'F. Daily Sales Report by Person',
                ['Sr.', 'Sales Person', 'Invoice Count', 'Period From', 'Period To', 'Remark', 'Total'],
                transaction['sales_by_person'],
                lambda row: [
                    escape(str(row['sr'])),
                    self._link_text(row['sales_person'], row['sales_person_link']),
                    self._link_text(str(row['no_payment_mode']), row['count_link']),
                    escape(transaction['period_label'].split(' to ')[0]),
                    escape(transaction['period_label'].split(' to ')[-1]),
                    'Sales summary by person',
                    self._link_amount(row['total'], row['total_link']),
                ],
                [("Total", 6), self._link_amount(transaction['sales_by_person_total'], transaction['sales_by_person_total_link'])],
                numeric_columns=[6],
            )),
        )

    def _render_toggle_section(self, content, is_open=True):
        return "<details class='dc_toggle_section' %s><summary class='dc_toggle_summary'>Collapse / Expand Section</summary><div class='dc_toggle_body'>%s</div></details>" % (
            'open="open"' if is_open else '',
            content,
        )

    def _render_transaction_table(self, title, headers, rows, row_renderer, footer, numeric_columns=None):
        numeric_columns = set(numeric_columns or [])
        body = ''.join(
            "<tr>%s</tr>" % ''.join(
                "<td%s>%s</td>" % (" class='dc_num'" if idx in numeric_columns else '', cell)
                for idx, cell in enumerate(row_renderer(row))
            ) for row in rows
        )
        footer_html = ''.join(
            "<td colspan='%s'>%s</td>" % (item[1], escape(item[0])) if isinstance(item, tuple) else "<td class='dc_num'>%s</td>" % item
            for item in footer
        )
        return "<div class='dc_title'>%s</div><table class='dc_table'><thead><tr>%s</tr></thead><tbody>%s<tr class='dc_total_row'>%s</tr></tbody></table>" % (
            escape(title),
            ''.join("<th>%s</th>" % escape(header) for header in headers),
            body,
            footer_html,
        )

    def _render_cash_movement_preview(self, movements):
        body = ''.join(
            "<tr><td>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td>%s</td></tr>" % (
                escape(row['label']),
                self._link_amount(row['opening'], row['links']['opening']),
                self._link_amount(row['today_sales'], row['links']['today_sales']),
                self._link_amount(row['cash_in'], row['links']['cash_in']),
                self._link_amount(row['cash_out'], row['links']['cash_out']),
                self._link_amount(row['closing_balance'], row['links']['closing_balance']),
                escape(row['remark']),
            ) for row in movements['rows']
        )
        totals = movements['totals']
        return "<div class='dc_title'>E. Cash Movements</div><table class='dc_table'><thead><tr><th>Branch</th><th>Opening</th><th>Today</th><th>Cash In</th><th>Cash Out</th><th>Closing Balance</th><th>Remark</th></tr></thead><tbody>%s<tr class='dc_total_row'><td>Total</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td>%s</td></tr></tbody></table>" % (
            body or "<tr><td colspan='7' class='dc_empty_note'>No cash movement data found.</td></tr>",
            self._link_amount(totals['opening'], totals['links']['opening']),
            self._link_amount(totals['today_sales'], totals['links']['today_sales']),
            self._link_amount(totals['cash_in'], totals['links']['cash_in']),
            self._link_amount(totals['cash_out'], totals['links']['cash_out']),
            self._link_amount(totals['closing_balance'], totals['links']['closing_balance']),
            'Opening + Cash In - Cash Out',
        )

    def _render_analysis_preview(self, analysis):
        rows_html = ''.join(
            "<tr><td>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num dc_diff'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num dc_diff'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td><td class='dc_num'>%s</td></tr>" % (
                escape(row['dt']),
                self._link_amount(row['daily_sales']['cm'], row['daily_sales']['cm_link']),
                self._link_amount(row['daily_sales']['lm'], row['daily_sales']['lm_link']),
                self._link_amount(row['daily_sales']['ly_smd'], row['daily_sales']['ly_smd_link']),
                self._link_amount(row['daily_sales']['variance'], row['daily_sales']['variance_link']),
                self._link_amount(row['average_sales']['cm'], row['average_sales']['cm_link']),
                self._link_amount(row['average_sales']['lm'], row['average_sales']['lm_link']),
                self._link_amount(row['average_sales']['ly_smd'], row['average_sales']['ly_smd_link']),
                self._link_amount(row['average_sales']['variance'], row['average_sales']['variance_link']),
                self._link_amount(row['cumulative_sales']['cm'], row['cumulative_sales']['cm_link']),
                self._link_amount(row['cumulative_sales']['lm'], row['cumulative_sales']['lm_link']),
                self._link_amount(row['cumulative_sales']['ly_smd'], row['cumulative_sales']['ly_smd_link']),
            ) for row in analysis['rows']
        )
        return """
        <div class="dc_preview dc_preview_shell">
            %s
            <div class="dc_card dc_card_spaced">
                <div class="dc_card_head">
                    <h2>Daily Sales Analysis</h2>
                    <span class="dc_card_suffix">%s to %s</span>
                </div>
                <div class="dc_scroll">
                <table class="dc_table">
                    <thead>
                        <tr>
                            <th rowspan="2">Dt.</th>
                            <th colspan="4">Daily Sales</th>
                            <th colspan="4">Average Sales</th>
                            <th colspan="3">Cumulative Sales</th>
                        </tr>
                        <tr class="subhead">
                            <th>CM</th><th>LM</th><th>LY SMD</th><th>Variance</th>
                            <th>CM</th><th>LM</th><th>LY SMD</th><th>Variance</th>
                            <th>CM</th><th>LM</th><th>LY SMD</th>
                        </tr>
                    </thead>
                    <tbody>%s</tbody>
                </table>
                </div>
            </div>
        </div>
        """ % (
            self._preview_style(),
            escape(analysis['current_start'].strftime('%d %b %Y')),
            escape(analysis['analysis_end'].strftime('%d %b %Y')),
            rows_html,
        )

    def _preview_style(self):
        return """
        <style>
            .dc_preview_shell{
                --dc-paper:#f6f2ea;
                --dc-card:#fffdf8;
                --dc-line:rgba(57,75,91,0.12);
                --dc-text:#243543;
                --dc-muted:#697887;
                --dc-link:#145f94;
                background:
                    radial-gradient(circle at top right, rgba(212,104,66,0.12), transparent 28%%),
                    radial-gradient(circle at left bottom, rgba(48,124,134,0.10), transparent 24%%),
                    linear-gradient(180deg,#faf7f1 0%%,#f1ece3 100%%);
                border-radius:28px;
                color:var(--dc-text);
                font-family:Cambria, Georgia, "Times New Roman", serif;
                padding:24px;
            }
            .dc_hero{display:flex;align-items:flex-end;justify-content:space-between;gap:18px;margin-bottom:18px}
            .dc_eyebrow{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:12px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase}
            .dc_title{font-size:34px;font-weight:700;line-height:1.05;margin-top:8px}
            .dc_subtitle{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:14px;line-height:1.5;margin-top:10px;max-width:760px}
            .dc_badge{background:linear-gradient(135deg,#233446,#415a77);border-radius:999px;color:#fff;font-family:Arial,sans-serif;font-size:12px;font-weight:700;letter-spacing:0.06em;padding:12px 16px;text-transform:uppercase}
            .dc_cards{display:grid;gap:16px;grid-template-columns:repeat(5,minmax(0,1fr));margin-bottom:18px}
            .dc_metric{border:1px solid rgba(57,75,91,0.08);border-radius:24px;box-shadow:0 18px 36px rgba(67,53,35,0.08);min-height:138px;padding:20px}
            .dc_metric_head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
            .dc_metric_label{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:12px;font-weight:700;letter-spacing:0.05em;text-transform:uppercase}
            .dc_metric_icon{align-items:center;background:rgba(255,255,255,0.72);border:1px solid rgba(57,75,91,0.08);border-radius:18px;display:inline-flex;font-size:18px;height:44px;justify-content:center;width:44px}
            .dc_metric_value{color:#182432;font-family:Arial,sans-serif;font-size:29px;font-weight:700;line-height:1.1;margin-top:18px}
            .dc_metric_note{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:12px;line-height:1.4;margin-top:8px}
            .dc_tone_coral{background:linear-gradient(180deg,rgba(255,244,239,0.98),rgba(255,232,221,0.96))}
            .dc_tone_ink{background:linear-gradient(180deg,rgba(239,244,249,0.98),rgba(225,233,241,0.96))}
            .dc_tone_green{background:linear-gradient(180deg,rgba(233,247,241,0.98),rgba(217,240,230,0.96))}
            .dc_tone_gold{background:linear-gradient(180deg,rgba(252,244,218,0.98),rgba(247,233,185,0.96))}
            .dc_tone_blue{background:linear-gradient(180deg,rgba(230,244,249,0.98),rgba(214,235,246,0.96))}
            .dc_chart_grid{display:grid;gap:16px;grid-template-columns:repeat(3,minmax(0,1fr))}
            .dc_chart,.dc_card{background:var(--dc-card);border:1px solid rgba(57,75,91,0.08);border-radius:24px;box-shadow:0 18px 36px rgba(67,53,35,0.08)}
            .dc_chart{padding:18px}
            .dc_chart_title{color:#1c2c3b;font-family:Arial,sans-serif;font-size:13px;font-weight:700;margin-bottom:8px}
            .dc_chart_legend{margin-bottom:8px}
            .dc_axis{fill:#758596;font-family:Arial,sans-serif;font-size:10px}
            .dc_card{padding:22px}
            .dc_card_spaced{margin-bottom:16px}
            .dc_card_head{align-items:baseline;display:flex;gap:10px;justify-content:space-between;margin-bottom:16px}
            .dc_card_head h2{color:#1b2a39;font-size:24px;font-weight:700;margin:0}
            .dc_card_suffix{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:13px}
            .dc_toggle_toolbar{margin-bottom:12px}
            .dc_toggle_note{color:var(--dc-muted);font-family:Arial,sans-serif;font-size:12px}
            .dc_toggle_section{background:#fff;border:1px solid var(--dc-line);border-radius:18px;margin-bottom:12px;overflow:hidden}
            .dc_toggle_summary{background:linear-gradient(135deg,#eef2f6,#dde5ec);cursor:pointer;font-family:Arial,sans-serif;font-size:12px;font-weight:700;letter-spacing:0.04em;list-style:none;padding:12px 16px;text-transform:uppercase}
            .dc_toggle_summary::-webkit-details-marker{display:none}
            .dc_toggle_body{padding:10px}
            .dc_scroll{max-height:460px;overflow:auto;border:1px solid var(--dc-line);border-radius:18px;background:#fff}
            .dc_scroll_tall{max-height:820px;padding:10px}
            .dc_table{border-collapse:collapse;font-family:Arial,sans-serif;font-size:12px;width:100%%}
            .dc_table th,.dc_table td{border-bottom:1px solid var(--dc-line);padding:10px 12px}
            .dc_table th{background:linear-gradient(135deg,#30475a,#49627c);color:#fff;font-size:11px;font-weight:700;letter-spacing:0.05em;position:sticky;text-align:left;text-transform:uppercase;top:0}
            .dc_table .subhead th{background:linear-gradient(135deg,#506882,#6b8198)}
            .dc_num{text-align:right}
            .dc_diff{background:rgba(230,240,252,0.72)}
            .dc_warn{background:rgba(250,226,167,0.65);font-weight:700}
            .dc_total_row td{background:#eef2f6;font-weight:700}
            .dc_branch{font-weight:700}
            .dc_link{color:var(--dc-link);font-weight:700;text-decoration:none}
            .dc_link:hover{text-decoration:underline}
            .dc_empty_note{color:var(--dc-muted);font-family:Arial,sans-serif;padding:18px;text-align:center}
            @media (max-width: 1280px){
                .dc_cards,.dc_chart_grid{grid-template-columns:repeat(2,minmax(0,1fr))}
            }
            @media (max-width: 767px){
                .dc_preview_shell{padding:16px}
                .dc_hero{align-items:flex-start;flex-direction:column}
                .dc_cards,.dc_chart_grid{grid-template-columns:1fr}
                .dc_card_head{align-items:flex-start;flex-direction:column}
                .dc_title{font-size:28px}
            }
        </style>
        """

    def _render_metric_card(self, label, value, note, tone_class, icon_class):
        return """
        <div class="dc_metric %s">
            <div class="dc_metric_head">
                <div class="dc_metric_label">%s</div>
                <div class="dc_metric_icon"><i class="fa %s"/></div>
            </div>
            <div class="dc_metric_value">%s</div>
            <div class="dc_metric_note">%s</div>
        </div>
        """ % (
            tone_class,
            escape(label),
            escape(icon_class),
            escape(self._fmt(value)),
            escape(note),
        )

    def _link_text(self, label, url):
        label = escape(str(label or ''))
        if not url:
            return label
        return "<a class='dc_link' href='%s'>%s</a>" % (escape(url), label)

    def _link_amount(self, value, url):
        return self._link_text(self._fmt(value), url)

    def _display_date(self, value):
        return value.strftime('%d %b %Y') if value else ''

    def _fmt(self, value):
        return '{:,.2f}'.format(value or 0.0)
