import base64
import io
from datetime import datetime, timedelta

try:
    from odoo.tools.misc import xlsxwriter
except ImportError:
    import xlsxwriter

from odoo import api, fields, models


class DailyGoodsReport(models.TransientModel):
    _name = 'daily.goods.report'
    _description = 'Daily Goods Report'

    report_date = fields.Date(
        string='Run Date',
        default=lambda self: fields.Date.context_today(self),
        required=True,
    )
    today_label = fields.Char(readonly=True)
    day_1_label = fields.Char(readonly=True)
    day_2_label = fields.Char(readonly=True)
    day_3_label = fields.Char(readonly=True)
    line_ids = fields.One2many('daily.goods.report.line', 'wizard_id', string='Goods Lines')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        report_date = fields.Date.to_date(values.get('report_date') or fields.Date.context_today(self))
        values.update(self._build_wizard_values(report_date))
        return values

    @api.onchange('report_date')
    def _onchange_report_date(self):
        if self.report_date:
            self.update(self._build_wizard_values(fields.Date.to_date(self.report_date)))

    def _get_report_days(self, report_date=None):
        report_date = fields.Date.to_date(report_date or self.report_date)
        yesterday = report_date - timedelta(days=1)
        return [yesterday - timedelta(days=offset) for offset in range(2, -1, -1)]

    def _get_company_ids(self):
        return self.env.user.company_ids.ids or [self.env.company.id]

    def _get_cost_revenue_type(self):
        return self.env.ref('account.data_account_type_direct_costs', raise_if_not_found=False) or self.env['account.account.type'].search([
            ('name', '=', 'Cost of Revenue'),
        ], limit=1)

    def _get_consumption_records(self, report_date):
        report_date = fields.Date.to_date(report_date)
        return self.env['daily.goods.consumption'].sudo().search([
            ('consume_date', '=', report_date),
            ('company_id', 'in', self._get_company_ids()),
        ])

    def _get_consumption_records_between(self, start_date, end_date):
        start_date = fields.Date.to_date(start_date)
        end_date = fields.Date.to_date(end_date)
        return self.env['daily.goods.consumption'].sudo().search([
            ('consume_date', '>=', start_date),
            ('consume_date', '<=', end_date),
            ('company_id', 'in', self._get_company_ids()),
        ])

    @api.model
    def _truncate_label(self, value, limit):
        value = (value or '').strip()
        return value[:limit]

    @api.model
    def _normalize_input_map(self, values):
        normalized = {}
        for key, value in (values or {}).items():
            if key in (False, None, ''):
                continue
            normalized[str(key)] = value
        return normalized

    @api.model
    def _coerce_float(self, value):
        if value in (False, None, ''):
            return False
        try:
            return float(value)
        except (TypeError, ValueError):
            return False

    @api.model
    def _get_manual_input_maps(self, filters=None):
        filters = filters or {}
        return (
            self._normalize_input_map(filters.get('opening_map')),
            self._normalize_input_map(filters.get('consumption_map')),
            self._normalize_input_map(filters.get('req_for_map')),
        )

    @api.model
    def _get_saved_input_maps(self, report_date):
        opening_map = {}
        consumption_map = {}
        req_for_map = {}
        for record in self._get_consumption_records(report_date):
            key = str(record.product_id.id)
            if record.has_opening_qty:
                opening_map[key] = record.opening_qty
            consumption_map[key] = record.qty
            req_for_map[key] = record.req_for or ''
        return opening_map, consumption_map, req_for_map

    @api.model
    def _apply_manual_inputs_to_rows(self, rows, opening_map=None, consumption_map=None, req_for_map=None):
        opening_map = opening_map or {}
        consumption_map = consumption_map or {}
        req_for_map = req_for_map or {}
        total_opening = 0.0
        total_consumed = 0.0
        total_closing = 0.0
        has_total_consumed = False
        has_total_closing = False

        for row in rows:
            if row.get('is_total'):
                continue
            product_key = str(row.get('product_id') or '')
            opening_qty = self._coerce_float(opening_map.get(product_key))
            qty_consumed = self._coerce_float(consumption_map.get(product_key))
            req_for = (req_for_map.get(product_key) or '').strip()
            if opening_qty is not False:
                row['opening_qty'] = opening_qty
                row['has_opening_qty'] = True
            else:
                row['has_opening_qty'] = False
            row['qty_consumed'] = qty_consumed if qty_consumed is not False else False
            row['has_qty_consumed'] = qty_consumed is not False
            row['req_for'] = req_for
            row['month_total'] = row.get('opening_qty', 0.0) + row.get('in_qty_today', 0.0)
            total_opening += row.get('opening_qty', 0.0)
            if row['has_qty_consumed']:
                row['closing_qty'] = row.get('opening_qty', 0.0) + row.get('in_qty_today', 0.0) - qty_consumed
                total_consumed += qty_consumed
                total_closing += row['closing_qty']
                has_total_consumed = True
                has_total_closing = True
            else:
                row['closing_qty'] = False

        total_row = next((row for row in rows if row.get('is_total')), False)
        if total_row:
            total_row['opening_qty'] = total_opening
            total_row['qty_consumed'] = total_consumed if has_total_consumed else False
            total_row['closing_qty'] = total_closing if has_total_closing else False
            total_row['has_qty_consumed'] = has_total_consumed
            total_row['req_for'] = ''
            total_row['month_total'] = total_row.get('opening_qty', 0.0) + total_row.get('in_qty_today', 0.0)
        return rows

    def _get_goods_line_domain(self, start_date, end_date, product_id=False, vendor_name=False):
        domain = [
            ('move_id.state', '=', 'posted'),
            ('move_id.move_type', '=', 'in_invoice'),
            ('display_type', '=', False),
            ('product_id', '!=', False),
            ('move_id.company_id', 'in', self._get_company_ids()),
            ('move_id.invoice_date', '>=', start_date),
            ('move_id.invoice_date', '<', end_date),
        ]
        cost_revenue_type = self._get_cost_revenue_type()
        if cost_revenue_type:
            domain.append(('account_id.user_type_id', '=', cost_revenue_type.id))
        if product_id:
            domain.append(('product_id', '=', product_id))
        if vendor_name:
            domain.append(('move_id.partner_id.name', '=ilike', vendor_name))
        return domain

    def _get_goods_account_lines(self, start_date, end_date, product_id=False, vendor_name=False):
        lines = self.env['account.move.line'].search(
            self._get_goods_line_domain(start_date, end_date, product_id=product_id, vendor_name=vendor_name),
        )
        return lines.sorted(
            key=lambda line: (
                line.move_id.invoice_date or fields.Date.from_string('1900-01-01'),
                line.move_id.id,
                line.id,
            ),
            reverse=True,
        )

    def _get_period_summary(self, start_date, end_date):
        result = self.env['account.move.line'].read_group(
            self._get_goods_line_domain(start_date, end_date),
            ['quantity:sum', 'price_subtotal:sum'],
            [],
        )
        values = result[0] if result else {}
        return {
            'qty': float(values.get('quantity', 0.0) or 0.0),
            'amount': float(values.get('price_subtotal', 0.0) or 0.0),
        }

    def _build_report_rows(self, report_date=None):
        report_date = fields.Date.to_date(report_date or self.report_date)
        month_start = report_date.replace(day=1)
        used_start = report_date - timedelta(days=29)
        account_lines = self._get_goods_account_lines(month_start, report_date + timedelta(days=1))

        product_map = {}
        for line in account_lines:
            invoice_day = fields.Date.to_date(line.move_id.invoice_date)
            if not invoice_day:
                continue

            product = line.product_id
            item_code = product.default_code or product.product_tmpl_id.default_code or ''
            if not item_code and product.display_name and product.display_name.startswith('[') and ']' in product.display_name:
                item_code = product.display_name.split(']', 1)[0].replace('[', '').strip()
            if not item_code:
                item_code = product.barcode or 'P%s' % product.id
            vendor_full_name = (line.move_id.partner_id.name or '').upper()
            row = product_map.setdefault(product.id, {
                'product_id': product.id,
                'item_code': (item_code or '').strip(),
                'item_name': (product.name or '').upper(),
                'vendor_name': '',
                'vendor_full_name': '',
                'opening_qty': 0.0,
                'has_opening_qty': False,
                'in_qty_today': 0.0,
                'qty_consumed': False,
                'has_qty_consumed': False,
                'closing_qty': False,
                'req_for': '',
                'vendor_qtys': {},
                'is_total': False,
            })
            if vendor_full_name:
                row['vendor_qtys'][vendor_full_name] = row['vendor_qtys'].get(vendor_full_name, 0.0) + line.quantity

            if month_start <= invoice_day < report_date:
                row['opening_qty'] += line.quantity
            elif invoice_day == report_date:
                row['in_qty_today'] += line.quantity

        for record in self._get_consumption_records_between(used_start, report_date):
            product = record.product_id
            if product.id in product_map:
                product_map[product.id]['has_recent_goods_out'] = True
                continue
            product_map[product.id] = {
                'product_id': product.id,
                'item_code': self._get_product_item_code(product),
                'item_name': (product.name or '').upper(),
                'vendor_name': '',
                'vendor_full_name': '',
                'opening_qty': 0.0,
                'has_opening_qty': False,
                'in_qty_today': 0.0,
                'qty_consumed': False,
                'has_qty_consumed': False,
                'closing_qty': False,
                'req_for': '',
                'vendor_qtys': {},
                'is_total': False,
                'has_recent_goods_out': True,
            }

        rows = []
        for row in product_map.values():
            month_total = row['opening_qty'] + row['in_qty_today']
            if month_total or row.get('has_recent_goods_out'):
                row['vendor_full_name'] = max(
                    row['vendor_qtys'].items(),
                    key=lambda item: item[1],
                    default=('', 0.0),
                )[0]
                row['vendor_name'] = self._truncate_label(row['vendor_full_name'], 10)
                row['month_total'] = month_total
                row.pop('vendor_qtys', None)
                rows.append(row)

        rows.sort(key=lambda row: (-row['opening_qty'], -row['in_qty_today'], (row['item_name'] or '').lower()))
        for index, row in enumerate(rows, start=1):
            row['sr_no'] = index

        totals = {
            'sr_no': False,
            'product_id': False,
            'item_code': '',
            'item_name': 'Total',
            'vendor_name': '',
            'vendor_full_name': '',
            'opening_qty': sum(row['opening_qty'] for row in rows),
            'in_qty_today': sum(row['in_qty_today'] for row in rows),
            'qty_consumed': False,
            'has_qty_consumed': False,
            'closing_qty': False,
            'req_for': '',
            'month_total': sum(row['month_total'] for row in rows),
            'is_total': True,
        }
        if rows:
            rows.append(totals)

        return report_date, rows

    @api.model
    def get_goods_dashboard_filters(self):
        report_date = fields.Date.context_today(self)
        return {
            'default_report_date': fields.Date.to_string(report_date),
        }

    @api.model
    def get_goods_dashboard_data(self, filters=None):
        filters = filters or {}
        report_date = fields.Date.to_date(filters.get('report_date') or fields.Date.context_today(self))
        report_date, rows = self._build_report_rows(report_date)
        saved_opening_map, saved_consumption_map, saved_req_for_map = self._get_saved_input_maps(report_date)
        opening_map, consumption_map, req_for_map = self._get_manual_input_maps(filters)
        merged_opening_map = dict(saved_opening_map)
        merged_opening_map.update(opening_map)
        merged_consumption_map = dict(saved_consumption_map)
        merged_consumption_map.update(consumption_map)
        merged_req_for_map = dict(saved_req_for_map)
        merged_req_for_map.update(req_for_map)
        rows = self._apply_manual_inputs_to_rows(rows, merged_opening_map, merged_consumption_map, merged_req_for_map)
        base_rows = [row for row in rows if not row.get('is_total')]
        active_rows = [
            row for row in base_rows
            if row.get('opening_qty') or row.get('in_qty_today') or row.get('has_qty_consumed') or row.get('req_for') or row.get('has_recent_goods_out')
        ]
        recent_zero_rows = []
        total_row = next((row for row in rows if row.get('is_total')), {
            'opening_qty': 0.0,
            'in_qty_today': 0.0,
            'qty_consumed': 0.0,
            'month_total': 0.0,
        })

        current_month_start = report_date.replace(day=1)
        previous_month_start = current_month_start - timedelta(days=1)
        previous_month_start = previous_month_start.replace(day=1)
        last_7_start = report_date - timedelta(days=7)
        last_15_start = report_date - timedelta(days=15)
        previous_month_summary = self._get_period_summary(previous_month_start, current_month_start)
        current_month_summary = self._get_period_summary(current_month_start, report_date)
        last_7_summary = self._get_period_summary(last_7_start, report_date)
        last_15_summary = self._get_period_summary(last_15_start, report_date)
        estimate_next_7_amount = (last_15_summary['amount'] / 15.0) * 7.0 if last_15_summary['amount'] else 0.0
        daily_forecast_amount = ((last_7_summary['amount'] / 7.0) * 0.3) if last_7_summary['amount'] else 0.0
        next_three_days = [report_date + timedelta(days=offset) for offset in range(3)]
        used_three_days = [{
            'label': report_date.strftime('%d-%b'),
            'qty': total_row['in_qty_today'],
        }]
        forecast_three_days = [{
            'label': next_three_days[idx].strftime('%d-%b'),
            'amount': daily_forecast_amount,
        } for idx in range(3)]
        last_30_start = report_date - timedelta(days=30)
        last_30_lines = self._get_goods_account_lines(last_30_start, report_date)
        item_chart_map = {}
        vendor_chart_map = {}
        for line in last_30_lines:
            product = line.product_id
            product_key = product.id
            item_code = product.default_code or product.product_tmpl_id.default_code or ''
            if not item_code and product.display_name and product.display_name.startswith('[') and ']' in product.display_name:
                item_code = product.display_name.split(']', 1)[0].replace('[', '').strip()
            if not item_code:
                item_code = product.barcode or 'P%s' % product.id
            item_label = ('[%s] %s' % (item_code, (product.name or '').upper())).strip() if item_code else (product.name or '').upper()
            vendor_full_name = (line.move_id.partner_id.name or '').upper() or 'N/A'

            item_totals = item_chart_map.setdefault(product_key, {
                'label': item_label,
                'product_id': product.id,
                'qty': 0.0,
                'amount': 0.0,
            })
            item_totals['qty'] += line.quantity
            item_totals['amount'] += line.price_subtotal

            vendor_totals = vendor_chart_map.setdefault(vendor_full_name, {
                'label': self._truncate_label(vendor_full_name, 10),
                'vendor_name': vendor_full_name,
                'qty': 0.0,
                'amount': 0.0,
            })
            vendor_totals['qty'] += line.quantity
            vendor_totals['amount'] += line.price_subtotal

        top_recent_zero_rows = recent_zero_rows[:10]
        table_source_rows = active_rows + top_recent_zero_rows
        top_items = sorted(item_chart_map.values(), key=lambda row: row['amount'], reverse=True)[:15]
        top_vendors = sorted(vendor_chart_map.values(), key=lambda row: row['amount'], reverse=True)[:15]
        table_rows = list(table_source_rows)
        if table_rows:
            table_rows.append({
                'sr_no': False,
                'product_id': False,
                'item_code': '',
                'item_name': 'Total',
                'vendor_name': '',
                'vendor_full_name': '',
                'opening_qty': sum(row['opening_qty'] for row in table_source_rows),
                'in_qty_today': sum(row['in_qty_today'] for row in table_source_rows),
                'qty_consumed': sum(row['qty_consumed'] for row in table_source_rows),
                'has_qty_consumed': any(row.get('has_qty_consumed') for row in table_source_rows),
                'closing_qty': sum(row['closing_qty'] for row in table_source_rows if row['closing_qty'] is not False) if any(row['closing_qty'] is not False for row in table_source_rows) else False,
                'req_for': '',
                'month_total': sum(row['month_total'] for row in table_source_rows),
                'is_total': True,
            })

        return {
            'company': self._truncate_label(self.env.company.name, 7),
            'report_date': fields.Date.to_string(report_date),
            'today_label': report_date.strftime('%d-%b'),
            'report_day_labels': [report_date.strftime('%d-%b')],
            'rows': table_rows,
            'summary': {
                'product_count': len(table_source_rows),
                'vendor_count': len(set(row['vendor_full_name'] for row in table_source_rows if row['vendor_full_name'])),
                'qty_to_date': total_row['opening_qty'],
                'three_day_total': total_row['in_qty_today'],
                'month_total': total_row['month_total'],
                'lm_qty': previous_month_summary['qty'],
                'lm_amount': previous_month_summary['amount'],
                'cm_qty': current_month_summary['qty'],
                'cm_amount': current_month_summary['amount'],
                'last_7_qty': last_7_summary['qty'],
                'last_7_amount': last_7_summary['amount'],
                'next_7_estimate_amount': estimate_next_7_amount,
                'used_three_days': used_three_days,
                'forecast_three_days': forecast_three_days,
            },
            'charts': {
                'daily_totals': [total_row['in_qty_today']],
                'top_items': {
                    'labels': [row['label'] for row in top_items],
                    'values': [row['amount'] for row in top_items],
                    'qtys': [row['qty'] for row in top_items],
                    'amounts': [row['amount'] for row in top_items],
                    'product_ids': [row['product_id'] for row in top_items],
                },
                'top_vendors': {
                    'labels': [row['label'] for row in top_vendors],
                    'values': [row['amount'] for row in top_vendors],
                    'qtys': [row['qty'] for row in top_vendors],
                    'amounts': [row['amount'] for row in top_vendors],
                    'vendor_names': [row['vendor_name'] for row in top_vendors],
                },
            },
        }

    @api.model
    def save_goods_dashboard_inputs(self, filters=None):
        filters = filters or {}
        report_date = fields.Date.to_date(filters.get('report_date') or fields.Date.context_today(self))
        opening_map, consumption_map, req_for_map = self._get_manual_input_maps(filters)
        model = self.env['daily.goods.consumption'].sudo()
        existing = {
            record.product_id.id: record
            for record in model.search([
                ('consume_date', '=', report_date),
                ('company_id', '=', self.env.company.id),
            ])
        }
        product_ids = set()
        product_ids.update(int(key) for key in opening_map.keys() if str(key).isdigit())
        product_ids.update(int(key) for key in consumption_map.keys() if str(key).isdigit())
        product_ids.update(int(key) for key in req_for_map.keys() if str(key).isdigit())
        for product_id in product_ids:
            product_key = str(product_id)
            has_opening_input = product_key in opening_map
            has_consumption_input = product_key in consumption_map
            has_req_for_input = product_key in req_for_map
            opening_qty = self._coerce_float(opening_map.get(product_key))
            qty = self._coerce_float(consumption_map.get(product_key))
            req_for = (req_for_map.get(product_key) or '').strip()
            record = existing.get(product_id)
            keeps_existing_opening = record and record.has_opening_qty and not has_opening_input
            keeps_existing_qty = record and record.qty and not has_consumption_input
            keeps_existing_req = record and record.req_for and not has_req_for_input
            if opening_qty is False and qty is False and not req_for and not keeps_existing_opening and not keeps_existing_qty and not keeps_existing_req:
                if record:
                    record.unlink()
                continue
            values = {
                'consume_date': report_date,
                'product_id': product_id,
                'company_id': self.env.company.id,
            }
            if has_opening_input:
                values.update({
                    'opening_qty': opening_qty if opening_qty is not False else 0.0,
                    'has_opening_qty': opening_qty is not False,
                })
            if has_consumption_input:
                values['qty'] = qty if qty is not False else 0.0
            if has_req_for_input:
                values['req_for'] = req_for
            if record:
                record.write(values)
            else:
                values.setdefault('opening_qty', 0.0)
                values.setdefault('has_opening_qty', False)
                values.setdefault('qty', 0.0)
                values.setdefault('req_for', '')
                model.create(values)
        return True

    @api.model
    def get_goods_movement_dashboard_filters(self, mode):
        report_date = fields.Date.context_today(self)
        return {
            'default_report_date': fields.Date.to_string(report_date),
            'mode': mode,
        }

    @api.model
    def get_goods_movement_dashboard_data(self, mode, filters=None):
        filters = filters or {}
        report_date = fields.Date.to_date(filters.get('report_date') or fields.Date.context_today(self))
        month_start = report_date.replace(day=1)
        report_days = [month_start + timedelta(days=offset) for offset in range((report_date - month_start).days + 1)]
        rows = self._build_goods_movement_rows(mode, report_days)
        total_qty = sum(row['total_qty'] for row in rows)
        top_rows = rows[:12]
        return {
            'mode': mode,
            'title': 'Goods In Report' if mode == 'in' else 'Goods Out Report',
            'report_date': fields.Date.to_string(report_date),
            'day_labels': [str(day.day) for day in report_days],
            'rows': rows,
            'summary': {
                'item_count': len(rows),
                'total_qty': total_qty,
                'avg_qty': (total_qty / len(rows)) if rows else 0.0,
            },
            'chart': {
                'labels': ['[%s] %s' % (row['item_code'], row['item_name']) for row in top_rows],
                'values': [row['total_qty'] for row in top_rows],
                'product_ids': [row['product_id'] for row in top_rows],
            },
        }

    @api.model
    def get_goods_combined_movement_dashboard_data(self, filters=None):
        filters = filters or {}
        report_date = fields.Date.to_date(filters.get('report_date') or fields.Date.context_today(self))
        month_start = report_date.replace(day=1)
        report_days = [month_start + timedelta(days=offset) for offset in range((report_date - month_start).days + 1)]
        rows = self._build_goods_combined_movement_rows(report_days)
        total_in_qty = sum(row['total_in_qty'] for row in rows)
        total_out_qty = sum(row['total_out_qty'] for row in rows)
        total_closing_qty = sum(row['closing_qty'] for row in rows)
        return {
            'title': 'Goods In/Out Report',
            'report_date': fields.Date.to_string(report_date),
            'day_labels': [str(day.day) for day in report_days],
            'rows': rows,
            'summary': {
                'item_count': len(rows),
                'total_in_qty': total_in_qty,
                'total_out_qty': total_out_qty,
                'closing_qty': total_closing_qty,
            },
        }

    def _build_goods_movement_rows(self, mode, report_days):
        day_index = {day: idx for idx, day in enumerate(report_days)}
        rows_map = {}
        saved_opening_map, saved_consumption_map, saved_req_for_map = self._get_saved_input_maps(report_days[-1])
        if mode == 'in':
            lines = self._get_goods_account_lines(report_days[0], report_days[-1] + timedelta(days=1))
            for line in lines:
                invoice_day = fields.Date.to_date(line.move_id.invoice_date)
                if invoice_day not in day_index:
                    continue
                product = line.product_id
                row = rows_map.setdefault(product.id, {
                    'product_id': product.id,
                    'item_code': self._get_product_item_code(product),
                    'item_name': (product.name or '').upper(),
                    'opening_qty': 0.0,
                    'closing_qty': 0.0,
                    'day_qtys': [0.0] * len(report_days),
                    'total_qty': 0.0,
                })
                qty = line.quantity or 0.0
                row['day_qtys'][day_index[invoice_day]] += qty
                row['total_qty'] += qty
        else:
            records = self.env['daily.goods.consumption'].sudo().search([
                ('consume_date', '>=', report_days[0]),
                ('consume_date', '<=', report_days[-1]),
                ('company_id', 'in', self._get_company_ids()),
            ])
            for record in records:
                consume_day = fields.Date.to_date(record.consume_date)
                if consume_day not in day_index:
                    continue
                product = record.product_id
                row = rows_map.setdefault(product.id, {
                    'product_id': product.id,
                    'item_code': self._get_product_item_code(product),
                    'item_name': (product.name or '').upper(),
                    'opening_qty': 0.0,
                    'closing_qty': 0.0,
                    'day_qtys': [0.0] * len(report_days),
                    'total_qty': 0.0,
                })
                qty = record.qty or 0.0
                row['day_qtys'][day_index[consume_day]] += qty
                row['total_qty'] += qty
        for product_id, row in rows_map.items():
            product_key = str(product_id)
            row['opening_qty'] = self._coerce_float(saved_opening_map.get(product_key)) or 0.0
            consumed_qty = self._coerce_float(saved_consumption_map.get(product_key)) or 0.0
            if mode == 'in':
                row['closing_qty'] = row['opening_qty'] + row['total_qty'] - consumed_qty
            else:
                row['closing_qty'] = row['opening_qty'] - row['total_qty']
        rows = sorted(rows_map.values(), key=lambda row: (-row['total_qty'], (row['item_name'] or '').lower()))
        for index, row in enumerate(rows, start=1):
            row['sr_no'] = index
        return rows

    def _build_goods_combined_movement_rows(self, report_days):
        day_index = {day: idx for idx, day in enumerate(report_days)}
        saved_opening_map, saved_consumption_map, saved_req_for_map = self._get_saved_input_maps(report_days[-1])
        rows_map = {}

        lines = self._get_goods_account_lines(report_days[0], report_days[-1] + timedelta(days=1))
        for line in lines:
            invoice_day = fields.Date.to_date(line.move_id.invoice_date)
            if invoice_day not in day_index:
                continue
            product = line.product_id
            row = rows_map.setdefault(product.id, {
                'product_id': product.id,
                'item_code': self._get_product_item_code(product),
                'item_name': (product.name or '').upper(),
                'opening_qty': 0.0,
                'closing_qty': 0.0,
                'day_lines': [{
                    'opening_qty': 0.0,
                    'in_qty': 0.0,
                    'out_qty': 0.0,
                    'closing_qty': 0.0,
                } for day in report_days],
                'total_in_qty': 0.0,
                'total_out_qty': 0.0,
            })
            qty = line.quantity or 0.0
            row['day_lines'][day_index[invoice_day]]['in_qty'] += qty
            row['total_in_qty'] += qty

        records = self.env['daily.goods.consumption'].sudo().search([
            ('consume_date', '>=', report_days[0]),
            ('consume_date', '<=', report_days[-1]),
            ('company_id', 'in', self._get_company_ids()),
        ])
        for record in records:
            consume_day = fields.Date.to_date(record.consume_date)
            if consume_day not in day_index:
                continue
            product = record.product_id
            row = rows_map.setdefault(product.id, {
                'product_id': product.id,
                'item_code': self._get_product_item_code(product),
                'item_name': (product.name or '').upper(),
                'opening_qty': 0.0,
                'closing_qty': 0.0,
                'day_lines': [{
                    'opening_qty': 0.0,
                    'in_qty': 0.0,
                    'out_qty': 0.0,
                    'closing_qty': 0.0,
                } for day in report_days],
                'total_in_qty': 0.0,
                'total_out_qty': 0.0,
            })
            qty = record.qty or 0.0
            row['day_lines'][day_index[consume_day]]['out_qty'] += qty
            row['total_out_qty'] += qty

        for product_id in [int(key) for key in saved_opening_map.keys() if str(key).isdigit()]:
            if product_id in rows_map:
                continue
            product = self.env['product.product'].browse(product_id)
            if not product.exists():
                continue
            rows_map[product_id] = {
                'product_id': product.id,
                'item_code': self._get_product_item_code(product),
                'item_name': (product.name or '').upper(),
                'opening_qty': 0.0,
                'closing_qty': 0.0,
                'day_lines': [{
                    'opening_qty': 0.0,
                    'in_qty': 0.0,
                    'out_qty': 0.0,
                    'closing_qty': 0.0,
                } for day in report_days],
                'total_in_qty': 0.0,
                'total_out_qty': 0.0,
            }

        for product_id, row in rows_map.items():
            running_qty = self._coerce_float(saved_opening_map.get(str(product_id))) or 0.0
            row['opening_qty'] = running_qty
            for day_line in row['day_lines']:
                day_line['opening_qty'] = running_qty
                running_qty = running_qty + day_line['in_qty'] - day_line['out_qty']
                day_line['closing_qty'] = running_qty
            row['closing_qty'] = running_qty

        rows = sorted(
            rows_map.values(),
            key=lambda row: (-(row['total_in_qty'] + row['total_out_qty']), (row['item_name'] or '').lower()),
        )
        for index, row in enumerate(rows, start=1):
            row['sr_no'] = index
        return rows

    def _get_product_item_code(self, product):
        item_code = product.default_code or product.product_tmpl_id.default_code or ''
        if not item_code and product.display_name and product.display_name.startswith('[') and ']' in product.display_name:
            item_code = product.display_name.split(']', 1)[0].replace('[', '').strip()
        return (item_code or product.barcode or 'P%s' % product.id).strip()

    @api.model
    def action_open_goods_movement_item(self, mode, filters=None, payload=None):
        filters = filters or {}
        payload = payload or {}
        report_date = fields.Date.to_date(filters.get('report_date') or fields.Date.context_today(self))
        month_start = report_date.replace(day=1)
        product_id = int(payload.get('product_id')) if payload.get('product_id') else False
        day_no = payload.get('day_no')
        range_start = month_start
        range_end = report_date + timedelta(days=1)
        if day_no:
            range_start = month_start + timedelta(days=int(day_no) - 1)
            range_end = range_start + timedelta(days=1)
        if mode == 'in':
            return {
                'type': 'ir.actions.act_window',
                'name': 'Journal Entry Lines',
                'res_model': 'account.move.line',
                'view_mode': 'tree,form',
                'views': [(False, 'tree'), (False, 'form')],
                'target': 'current',
                'domain': self._get_goods_line_domain(range_start, range_end, product_id=product_id),
            }
        domain = [
            ('consume_date', '>=', range_start),
            ('consume_date', '<', range_end),
            ('company_id', 'in', self._get_company_ids()),
        ]
        if product_id:
            domain.append(('product_id', '=', product_id))
        return {
            'type': 'ir.actions.act_window',
            'name': 'Goods Consumption',
            'res_model': 'daily.goods.consumption',
            'view_mode': 'tree,form',
            'views': [(False, 'tree'), (False, 'form')],
            'target': 'current',
            'domain': domain,
        }

    @api.model
    def action_open_goods_dashboard_item(self, filters=None, payload=None):
        if isinstance(filters, dict):
            normalized_filters = filters
            normalized_payload = payload if isinstance(payload, dict) else {}
        elif isinstance(filters, (int, str)):
            normalized_filters = {}
            normalized_payload = {'product_id': filters}
            if isinstance(payload, dict):
                normalized_payload.update(payload)
        else:
            normalized_filters = {}
            normalized_payload = payload if isinstance(payload, dict) else {}

        report_date = fields.Date.to_date(normalized_filters.get('report_date') or fields.Date.context_today(self))
        month_start = report_date.replace(day=1)
        scope = normalized_payload.get('scope') or 'month'
        product_value = normalized_payload.get('product_id')
        product_id = int(product_value) if product_value not in (False, None, '') else False
        vendor_name = normalized_payload.get('vendor_name')

        range_start = month_start
        range_end = report_date + timedelta(days=1)
        if scope == 'opening':
            range_end = report_date
        elif scope == 'last_30_days':
            range_start = report_date - timedelta(days=30)
        elif scope == 'today':
            range_start = report_date
            range_end = report_date + timedelta(days=1)

        domain = self._get_goods_line_domain(range_start, range_end, product_id=product_id, vendor_name=vendor_name)

        return {
            'type': 'ir.actions.act_window',
            'name': 'Journal Entry Lines',
            'res_model': 'account.move.line',
            'view_mode': 'tree,form',
            'views': [(False, 'tree'), (False, 'form')],
            'target': 'current',
            'domain': domain,
            'context': {
                'search_default_group_by_move': 0,
            },
        }

    @api.model
    def action_print_dashboard_pdf(self, filters=None):
        wizard = self.create({
            'report_date': fields.Date.to_date((filters or {}).get('report_date') or fields.Date.context_today(self)),
        })
        wizard._onchange_report_date()
        wizard._apply_manual_inputs(filters or {})
        return wizard.check_report()

    @api.model
    def action_export_dashboard_xlsx(self, filters=None):
        wizard = self.create({
            'report_date': fields.Date.to_date((filters or {}).get('report_date') or fields.Date.context_today(self)),
        })
        wizard._onchange_report_date()
        wizard._apply_manual_inputs(filters or {})
        return wizard.action_export_xlsx()

    def _apply_manual_inputs(self, filters=None):
        opening_map, consumption_map, req_for_map = self._get_manual_input_maps(filters)
        for line in self.line_ids:
            product_key = str(line.product_id.id or '')
            opening_qty = self._coerce_float(opening_map.get(product_key))
            qty_consumed = self._coerce_float(consumption_map.get(product_key))
            if opening_qty is not False:
                line.opening_qty = opening_qty
            line.qty_consumed = qty_consumed if qty_consumed is not False else 0.0
            line.has_qty_consumed = qty_consumed is not False
            line.req_for = (req_for_map.get(product_key) or '').strip()

    def _build_wizard_values(self, report_date):
        _, rows = self._build_report_rows(report_date)
        line_commands = [(5, 0, 0)]
        for row in rows:
            line_commands.append((0, 0, {
                'sr_no': row.get('sr_no'),
                'product_id': row['product_id'],
                'item_code': row['item_code'],
                'item_name': row['item_name'],
                'vendor_name': row['vendor_name'],
                'opening_qty': row['opening_qty'],
                'in_qty_today': row['in_qty_today'],
                'qty_consumed': row['qty_consumed'],
                'has_qty_consumed': row.get('has_qty_consumed', False),
                'closing_qty': '',
                'month_total': row['month_total'],
                'req_for': row.get('req_for', ''),
                'is_total': row['is_total'],
            }))
        return {
            'today_label': report_date.strftime('%d-%b'),
            'day_1_label': '',
            'day_2_label': '',
            'day_3_label': '',
            'line_ids': line_commands,
        }

    def check_report(self):
        self.ensure_one()
        report_date, rows = self._build_report_rows(fields.Date.to_date(self.report_date))
        data = {
            'form': {
                'company': self._truncate_label(self.env.company.name, 7),
                'report_date': self.report_date,
                'today_label': fields.Date.to_date(self.report_date).strftime('%d-%b'),
                'rows': self._get_export_rows(),
            }
        }
        return self.env.ref('daily_reports_saaskul.daily_goods_report_action').report_action(self, data=data)

    def action_export_xlsx(self):
        self.ensure_one()
        report_date, rows = self._build_report_rows(fields.Date.to_date(self.report_date))
        data = {
            'company': self._truncate_label(self.env.company.name, 7),
            'report_date': self.report_date,
            'today_label': fields.Date.to_date(self.report_date).strftime('%d-%b'),
            'rows': self._get_export_rows(),
        }
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        self.env['report.daily_reports_saaskul.daily_goods_report_xlsx'].generate_xlsx_report(workbook, data, self)
        workbook.close()
        attachment = self.env['ir.attachment'].create({
            'name': 'Daily_Goods_Report_%s.xlsx' % fields.Date.to_string(fields.Date.to_date(self.report_date)),
            'type': 'binary',
            'datas': base64.b64encode(output.getvalue()),
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'res_model': self._name,
            'res_id': self.id,
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    def _get_export_rows(self):
        self.ensure_one()
        rows = []
        for line in self.line_ids:
            rows.append({
                'sr_no': line.sr_no,
                'product_id': line.product_id.id,
                'item_code': line.item_code,
                'item_name': line.item_name,
                'vendor_name': line.vendor_name,
                'opening_qty': line.opening_qty,
                'in_qty_today': line.in_qty_today,
                'qty_consumed': line.qty_consumed if line.has_qty_consumed else False,
                'has_qty_consumed': line.has_qty_consumed,
                'closing_qty': line.closing_qty if line.has_qty_consumed else False,
                'req_for': line.req_for,
                'is_total': line.is_total,
            })
        return rows


class DailyGoodsReportLine(models.TransientModel):
    _name = 'daily.goods.report.line'
    _description = 'Daily Goods Report Line'
    _order = 'is_total, item_code, item_name, id'

    wizard_id = fields.Many2one('daily.goods.report', required=True, ondelete='cascade')
    sr_no = fields.Integer(string='Sr.', readonly=True)
    product_id = fields.Many2one('product.product', string='Product', readonly=True)
    item_code = fields.Char(readonly=True)
    item_name = fields.Char(readonly=True)
    vendor_name = fields.Char(string='Vendor', readonly=True)
    opening_qty = fields.Float(string='Opening Qty', readonly=True)
    in_qty_today = fields.Float(string='Qty In Today', readonly=True)
    day_1_qty = fields.Float(readonly=True)
    day_2_qty = fields.Float(readonly=True)
    day_3_qty = fields.Float(readonly=True)
    month_total = fields.Float(readonly=True)
    qty_consumed = fields.Float()
    has_qty_consumed = fields.Boolean()
    closing_qty = fields.Float(compute='_compute_closing_qty', readonly=True)
    req_for = fields.Char()
    is_total = fields.Boolean(readonly=True)

    @api.depends('qty_consumed', 'opening_qty', 'in_qty_today', 'has_qty_consumed')
    def _compute_closing_qty(self):
        for line in self:
            line.closing_qty = (line.opening_qty + line.in_qty_today - line.qty_consumed) if line.has_qty_consumed else 0.0

    def action_open_purchase_lines(self):
        self.ensure_one()
        if not self.product_id or self.is_total:
            return False

        report_date = fields.Date.to_date(self.wizard_id.report_date)
        month_start = report_date.replace(day=1)
        return {
            'type': 'ir.actions.act_window',
            'name': 'Journal Entry Lines',
            'res_model': 'account.move.line',
            'view_mode': 'tree,form',
            'target': 'current',
            'domain': self.wizard_id._get_goods_line_domain(month_start, report_date + timedelta(days=1), product_id=self.product_id.id),
            'context': {},
        }


class DailyGoodsReportXlsx(models.AbstractModel):
    _name = 'report.daily_reports_saaskul.daily_goods_report_xlsx'
    _description = 'Daily Goods Report XLSX'

    def generate_xlsx_report(self, workbook, data, records):
        sheet = workbook.add_worksheet('Daily Goods')
        header = workbook.add_format({'bold': True, 'align': 'center', 'bg_color': '#D9E1F2', 'border': 1})
        text = workbook.add_format({'border': 1})
        number = workbook.add_format({'border': 1, 'align': 'right', 'num_format': '#,##0'})
        total_text = workbook.add_format({'border': 1, 'bold': True, 'bg_color': '#D9D9D9'})
        total_number = workbook.add_format({'border': 1, 'bold': True, 'align': 'right', 'bg_color': '#D9D9D9', 'num_format': '#,##0'})

        sheet.set_column(0, 0, 8)
        sheet.set_column(1, 1, 14)
        sheet.set_column(2, 2, 34)
        sheet.set_column(3, 3, 12)
        sheet.set_column(4, 8, 12)
        sheet.set_column(9, 9, 18)

        row = 0
        sheet.merge_range(row, 0, row, 9, data.get('company') or '', header)
        row += 1
        sheet.merge_range(row, 0, row, 9, 'Daily Goods Report', header)
        row += 1
        sheet.write(row, 0, 'Run Date', header)
        sheet.write(row, 1, str(data.get('report_date') or ''), text)
        row += 2

        headers = ['Sr.', 'Item Code', 'Item Name', 'Vendor', 'Opening Qty', 'Qty In Today %s' % (data.get('today_label') or ''), 'Qty Out Today %s' % (data.get('today_label') or ''), 'Qty Closing', 'New Req.', 'Details']
        for col, value in enumerate(headers):
            sheet.write(row, col, value, header)
        row += 1

        for line in data.get('rows', []):
            is_total = line.get('is_total')
            txt_fmt = total_text if is_total else text
            num_fmt = total_number if is_total else number
            sheet.write(row, 0, line.get('sr_no') or '', txt_fmt)
            sheet.write(row, 1, line.get('item_code') or '', txt_fmt)
            sheet.write(row, 2, line.get('item_name') or '', txt_fmt)
            sheet.write(row, 3, line.get('vendor_name') or '', txt_fmt)
            sheet.write(row, 4, line.get('opening_qty') or 0.0, num_fmt)
            sheet.write(row, 5, line.get('in_qty_today') or 0.0, num_fmt)
            sheet.write(row, 6, line.get('qty_consumed') or 0.0, num_fmt)
            sheet.write(row, 7, line.get('closing_qty') or '', num_fmt if line.get('closing_qty') not in (False, None, '') else txt_fmt)
            sheet.write(row, 8, line.get('req_for') or '', txt_fmt)
            sheet.write(row, 9, '' if is_total else 'Details', txt_fmt)
            row += 1


class DailyGoodsReportTemplate(models.AbstractModel):
    _name = 'report.daily_reports_saaskul.daily_goods_report_template'
    _description = 'Daily Goods Report Template'

    @api.model
    def _get_report_values(self, docids, data=None):
        return data['form']
