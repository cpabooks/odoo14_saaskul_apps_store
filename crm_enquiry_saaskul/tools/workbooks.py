"""Excel files of the module: door calculator set, general estimation, budget sheet and the enquiry register."""
import datetime
import io
import os
import re
import zipfile
from xml.sax.saxutils import escape

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

from .bom_workbook import add_bom, add_logo
from .enquiry_xlsx import LAYOUTS
from .xl_eval import Workbook

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'door_calculator_template.xlsx')
DOOR_TABS = {
    'cover': 'COVER', 'quotation': 'QUOTATION', 'price': 'PRICE SCHEDULE', 'door': 'DOOR SCHEDULE',
    'hardware': 'HARDWARE', 'material': 'MATERIAL LIST', 'bom': 'BOM', 'bomdetail': 'BOM DETAIL', 'rates': 'RATES',
    'howto': 'HOW TO USE', 'budget': 'BUDGET SHEET',
}
GENERAL_TABS = {'bom': 'BOM', 'bomdetail': 'BOM DETAIL', 'estimation': 'ESTIMATION', 'quotation': 'QUOTATION',
                'budget': 'BUDGET SHEET'}
LIMITS = {'doors': 200, 'hardware': 300, 'sets': 30, 'frame': 12, 'stc': 6, 'vision': 6, 'fire': 8}
_OPTION_CELLS = {'frame': (7, 12, True), 'stc': (29, 6, False), 'vision': (40, 6, False), 'fire': (51, 8, False)}
_RATE_ROWS = {
    'density': 7, 'honeycomb_area': 11, 'caps_qty': 16, 'reinf_frame': 20, 'reinf_leaf': 21, 'powder_leaf': 24,
    'powder_frame': 25, 'coil_a': 29, 'coil_b': 30, 'sheet_allowance': 31, 'leaf_bend': 32, 'frame_stop': 33,
    'clear_single': 34, 'clear_double': 35, 'leaf_w_single': 36, 'leaf_w_double': 37, 'leaf_h': 38, 'fire_label': 41,
    'delivery': 42, 'door_divisor': 51, 'hw_divisor': 52, 'frame_addon_lm': 53, 'set_addon': 54, 'uplift': 55,
    'install_single': 56, 'install_double': 57, 'rounding': 58,
}
_MATERIAL_ROWS = {
    'gi': 6, 'powder': 7, 'reinforcement': 8, 'honeycomb': 9, 'glue': 10, 'rockwool': 11, 'polyurethane': 12,
    'consumables': 13, 'caps': 14,
}

_THIN = Side(style='thin', color='999999')
_BOX = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEAD = PatternFill('solid', fgColor='1F3864')
_SOFT = PatternFill('solid', fgColor='D9E2F3')
_INPUT = PatternFill('solid', fgColor='FFF9E5')


class TooLarge(Exception):
    """The records do not fit the rows of the workbook."""


def _num(value):
    return int(value) if float(value).is_integer() else value


# ------------------------------------------------------------------ door calculator
def door_workbook(data):
    """data: plain values from enquiry.estimation._workbook_data()."""
    doors, hardware, sets = data['doors'], data['hardware'], data['sets']
    for key, rows in (('doors', doors), ('hardware', hardware), ('sets', sets)):
        if len(rows) > LIMITS[key]:
            raise TooLarge('The Excel calculator holds %s %s, this estimation has %s.' % (LIMITS[key], key, len(rows)))
    wb = openpyxl.load_workbook(TEMPLATE)
    cover, schedule, rates = wb['COVER'], wb['DOOR SCHEDULE'], wb['RATES']
    for cell, value in data['cover'].items():
        cover[cell].value = value or None
    for cell, value in data['quotation'].items():
        wb['QUOTATION'][cell].value = value
    rate = data['rate']
    for name, row in _RATE_ROWS.items():
        rates.cell(row, 2).value = _num(rate[name]) or (None if name == 'coil_b' else 0)
    rates['B45'].value = 'Cost-plus' if rate['method'] == 'cost_plus' else 'Divisor'
    rates['B59'].value = data['vat_rate']
    rates['B22'].value = 1.0 / rate['powder_leaf'] if rate['powder_leaf'] else 0
    rates['B23'].value = 1.0 / rate['powder_frame'] if rate['powder_frame'] else 0
    for cell, name in (('F4', 'door_overhead'), ('G4', 'door_margin'), ('I4', 'hw_overhead'), ('J4', 'hw_margin')):
        schedule[cell].value = rate[name]
    for name, row in _MATERIAL_ROWS.items():
        wb['MATERIAL LIST'].cell(row, 4).value = _num(rate[name])
    for row, name in ((22, 'Honeycomb'), (23, 'Rockwool'), (24, 'Polyurethane')):
        rates.cell(row, 11).value = rate['options']['infill'].get(name, 0.0)
    for kind, (first, count, described) in _OPTION_CELLS.items():
        rows = data['options'][kind]
        if len(rows) > count:
            raise TooLarge('The Excel calculator holds %s %s options, this price book has %s.' % (count, kind, len(rows)))
        for pos in range(count):
            code, name, value = rows[pos] if pos < len(rows) else (None, None, None)
            rates.cell(first + pos, 6).value = code
            if described:
                rates.cell(first + pos, 7).value = name
            rates.cell(first + pos, 8 if described else 7).value = value
    thicknesses = {10: sorted({d[8] for d in doors}), 11: sorted({d[9] for d in doors})}
    for col, used in thicknesses.items():
        # the BOM totals the steel by the thicknesses listed here
        listed = [rates.cell(row, col).value for row in range(7, 12)]
        extra = [value for value in used if value not in listed]
        unused = [pos for pos, value in enumerate(listed) if value not in set().union(*thicknesses.values())]
        for value in extra:
            if not unused:
                raise TooLarge('The Excel BOM holds 5 sheet thicknesses, this schedule has more.')
            pos = unused.pop()
            for column in (10, 11):
                rates.cell(7 + pos, column).value = value
    for pos, row in enumerate(hardware):
        for col, value in enumerate(row, 1):
            wb['HARDWARE'].cell(7 + pos, col).value = value
    for pos, (code, name) in enumerate(sets):
        wb['HARDWARE'].cell(7 + pos, 12).value = code
        wb['HARDWARE'].cell(7 + pos, 13).value = name or None
    for pos, row in enumerate(doors):
        for col, value in enumerate(row, 2):
            schedule.cell(7 + pos, col).value = value
    if data['currency'] != 'AED':
        _swap_currency(wb, data['currency'])
    _letterhead(wb, data)
    budget_sheet(wb, data)
    return wb


def _letterhead(wb, data):
    """Company name and logo on the pages that go to the client."""
    for title, cell in (('COVER', 'D2'), ('QUOTATION', 'D2')):
        ws = wb[title]
        ws[cell].value = data['company']
        ws[cell].font = Font(name='Calibri', size=16, bold=True, color='1F3864')
    for title, cell in (('COVER', 'B1'), ('QUOTATION', 'A1'), ('BOM', 'A1'), ('BOM DETAIL', 'A1')):
        add_logo(wb[title], data['logo'], cell)
    for title in ('BOM', 'BOM DETAIL'):
        wb[title]['C1'].value = wb[title]['C1'].value.replace('COMPANY', data['company'])


def _swap_currency(wb, currency):
    for ws in wb.worksheets:
        for cell in ws._cells.values():
            if isinstance(cell.value, str) and 'AED' in cell.value:
                cell.value = cell.value.replace('AED', currency)


def _values(book, ws):
    """coordinate -> calculated value of every formula cell of the sheet."""
    result = {}
    for cell in ws._cells.values():
        raw = getattr(cell.value, 'text', cell.value)
        if isinstance(raw, str) and raw.startswith('='):
            result[cell.coordinate] = book.safe_value(ws.title, cell.row, cell.column)
    return result


def full_file(wb):
    """All tabs with live formulas, each formula cell also keeps its calculated value."""
    book = Workbook(wb)
    values = [_values(book, ws) for ws in wb.worksheets]
    wb.calculation.fullCalcOnLoad = True
    raw = io.BytesIO()
    wb.save(raw)
    out = io.BytesIO()
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            match = re.fullmatch(r'xl/worksheets/sheet(\d+)\.xml', item.filename)
            if match:
                content = _with_values(content.decode('utf-8'), values[int(match.group(1)) - 1]).encode('utf-8')
            target.writestr(item, content)
    return out.getvalue()


def _with_values(xml, values):
    def fill(match):
        ref, attrs, formula = match.group(1), match.group(2), match.group(3)
        value = values.get(ref)
        attrs = re.sub(r'\s+t="[^"]*"', '', attrs)
        if isinstance(value, bool):
            kind, text = ' t="b"', str(int(value))
        elif isinstance(value, (int, float)):
            kind, text = '', repr(value)
        elif isinstance(value, datetime.datetime):
            kind, text = '', repr(to_excel(value))
        elif value is None:
            kind, text = '', '0'
        else:
            kind, text = (' t="e"' if value.startswith('#') and value[-1] in '!?A' else ' t="str"'), escape(value)
        return '<c r="%s"%s%s>%s<v>%s</v></c>' % (ref, attrs, kind, formula, text)
    return re.sub(r'<c r="([A-Z]+\d+)"([^>]*)>(<f[^>]*>.*?</f>)\s*<v\s*/?>(?:</v>)?</c>', fill, xml, flags=re.S)


def single_tab(wb, title):
    """One tab on its own: values in place of the formulas, because the other sheets are not in the file."""
    ws = wb[title]
    for coordinate, value in _values(Workbook(wb), ws).items():
        ws[coordinate].value = value
    ws.data_validations.dataValidation = []
    for other in [sheet for sheet in wb.worksheets if sheet is not ws]:
        wb.remove(other)
    _hide_empty_rows(ws)
    return to_bytes(wb)


def _hide_empty_rows(ws):
    """Rows kept for more doors stay out of sight in a one-tab file."""
    used = max((cell.row for cell in ws._cells.values() if cell.value not in (None, '')), default=0)
    filled = {cell.row for cell in ws._cells.values() if cell.value not in (None, '', 0)}
    if ws.title in ('PRICE SCHEDULE', 'DOOR SCHEDULE', 'HARDWARE', 'BOM', 'BOM DETAIL'):
        for row in range(7, used + 1):
            if row not in filled:
                ws.row_dimensions[row].hidden = True


def to_bytes(wb):
    stream = io.BytesIO()
    wb.save(stream)
    return stream.getvalue()


# ------------------------------------------------------------------ budget sheet and general estimation
def _put(ws, row, col, value, bold=False, fill=None, number=None, box=True, align=None, color=None):
    cell = ws.cell(row, col, value)
    cell.font = Font(name='Calibri', size=10, bold=bold, color=color)
    cell.alignment = Alignment(vertical='center', wrap_text=True, horizontal=align)
    if fill:
        cell.fill = fill
    if number:
        cell.number_format = number
    if box:
        cell.border = _BOX
    return cell


def _title(ws, text, last):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    cell = ws.cell(1, 1, text)
    cell.font = Font(name='Calibri', size=14, bold=True, color='1F3864')
    cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 28


def _widths(ws, widths):
    for pos, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(pos)].width = width


def _page(ws, landscape=False):
    ws.sheet_view.showGridLines = False
    ws.page_setup.paperSize = 9
    ws.page_setup.orientation = 'landscape' if landscape else 'portrait'
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr = openpyxl.worksheet.properties.PageSetupProperties(fitToPage=True)


def budget_sheet(wb, data):
    """SALES ORDER BUDGET SHEET."""
    ws = wb.create_sheet('BUDGET SHEET')
    budget = data['budget']
    _title(ws, 'SALES ORDER BUDGET SHEET', 4)
    row = 3
    for left, value, right, other in budget['header']:
        _put(ws, row, 1, left, True, _SOFT)
        _put(ws, row, 2, value, align='left')
        _put(ws, row, 3, right, True, _SOFT)
        _put(ws, row, 4, other, align='left')
        row += 1
    row += 1
    for col, head in enumerate(('SN', 'Expense Description', 'Estimated Budget Amount (%s)' % data['currency'], 'Remarks'), 1):
        _put(ws, row, col, head, True, _HEAD, align='center', color='FFFFFF')
    first = row + 1
    for pos, (name, amount, remarks) in enumerate(budget['lines'], 1):
        row += 1
        _put(ws, row, 1, pos, align='center')
        _put(ws, row, 2, name)
        _put(ws, row, 3, amount, fill=_INPUT, number='#,##0.00')
        _put(ws, row, 4, remarks or None)
    total = row + 1
    body = '=SUM(C%d:C%d)' % (first, row) if budget['lines'] else 0
    for pos, (label, value, number) in enumerate((
            ('Budget Totals', body, '#,##0.00'), ('Net SO Value', budget['value'], '#,##0.00'),
            ('Budgeted Profit', '=C%d-C%d' % (total + 1, total), '#,##0.00'),
            ('Budgeted Profit %%', '=IF(C%d=0,0,C%d/C%d)' % (total + 1, total + 2, total + 1), '0.00%'))):
        _put(ws, total + pos, 2, label.replace('%%', '%'), True, _SOFT)
        _put(ws, total + pos, 3, value, True, _SOFT, number)
    row = total + 5
    for col, head in enumerate(('', 'Approval', 'Approved (Y/N) / By', 'Date'), 1):
        _put(ws, row, col, head, True, _SOFT)
    for label, by, date in budget['approvals']:
        row += 1
        _put(ws, row, 1, None)
        _put(ws, row, 2, label)
        _put(ws, row, 3, by)
        _put(ws, row, 4, date)
    _widths(ws, (20, 44, 34, 34))
    _page(ws)
    return ws


def general_workbook(data):
    """Material / labour / overhead estimation with its quotation and budget sheet."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'ESTIMATION'
    cur = data['currency']
    _title(ws, 'ESTIMATION  %s' % data['ref'], 8)
    row = 3
    for label, value in data['info']:
        _put(ws, row, 1, label, True, _SOFT)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        ws.merge_cells(start_row=row, start_column=3, end_row=row, end_column=8)
        _put(ws, row, 3, value or None, align='left')
        row += 1
    totals = []
    for kind, rows in data['costs']:
        if data.get('products') and not rows:
            continue  # costed per final product: the empty sections are left out
        row += 1
        _put(ws, row, 1, kind.upper(), True, box=False)
        row += 1
        for col, head in enumerate(('SN', 'Description', 'Qty / Hours', 'Unit', 'Unit Cost (%s)' % cur, 'Discount %',
                                    'Amount (%s)' % cur, 'Product'), 1):
            _put(ws, row, col, head, True, _HEAD, align='center', color='FFFFFF')
        first = row + 1
        for pos, (description, qty, uom, cost, discount, product) in enumerate(rows, 1):
            row += 1
            for col, value in enumerate((pos, description, qty, uom, cost, discount), 1):
                _put(ws, row, col, value, fill=_INPUT if col in (3, 5, 6) else None,
                     number='#,##0.00' if col in (3, 5, 6) else None)
            _put(ws, row, 7, '=C%d*E%d*(1-F%d/100)' % (row, row, row), number='#,##0.00')
            _put(ws, row, 8, product or None)
        last = row
        row += 1
        _put(ws, row, 2, '%s Total' % kind, True, _SOFT)
        _put(ws, row, 7, '=SUM(G%d:G%d)' % (first, last) if rows else 0, True, _SOFT, '#,##0.00')
        totals.append('G%d' % row)
    products = data.get('products') or []
    sold = None
    if products:
        row += 1
        _put(ws, row, 1, 'FINAL PRODUCTS (cost from BOM DETAIL)', True, box=False)
        row += 1
        for col, head in enumerate(('SN', 'Final Product', 'Qty', 'Unit', 'Cost / Unit (%s)' % cur,
                                    'Selling / Unit (%s)' % cur, 'Selling Total (%s)' % cur, 'Total Cost (%s)' % cur), 1):
            _put(ws, row, col, head, True, _HEAD, align='center', color='FFFFFF')
        first = row + 1
        for pos, (name, qty, uom, unit_cost, price) in enumerate(products, 1):
            row += 1
            for col, value in enumerate((pos, name, qty, uom, unit_cost, price), 1):
                _put(ws, row, col, value, number='#,##0.00' if col in (3, 5, 6) else None)
            _put(ws, row, 7, '=C%d*F%d' % (row, row), number='#,##0.00')
            _put(ws, row, 8, '=C%d*E%d' % (row, row), number='#,##0.00')
        row += 1
        _put(ws, row, 2, 'Final Products Total', True, _SOFT)
        _put(ws, row, 7, '=SUM(G%d:G%d)' % (first, row - 1), True, _SOFT, '#,##0.00')
        _put(ws, row, 8, '=SUM(H%d:H%d)' % (first, row - 1), True, _SOFT, '#,##0.00')
        sold = 'G%d' % row
    row += 2
    cells = {}
    amount = '=ROUNDUP(ROUND({other}*(1+{overhead}+{margin}),6),0)'
    if sold:
        amount = '=ROUNDUP(ROUND({other}*(1+{overhead}+{margin})+%s,6),0)' % sold
    for key, label, value, number in (
            ('other', 'Cost of the other lines' if products else 'Total Cost',
             '=%s' % '+'.join(totals) if totals else 0, '#,##0.00'),
            ('overhead', 'Overhead on cost', data['overhead_pct'], '0.00%'),
            ('margin', 'Margin on cost', data['margin_pct'], '0.00%'),
            ('amount', 'TOTAL AMOUNT', amount, '#,##0.00'),
            ('rate', 'VAT rate', data['vat_rate'], '0%'),
            ('vat', 'VAT', '=ROUNDUP(ROUND({amount}*{rate},6),0)', '#,##0.00'),
            ('total', 'TOTAL AMOUNT WITH VAT', '={amount}+{vat}', '#,##0.00')):
        cells[key] = 'G%d' % row
        if isinstance(value, str):
            value = value.format(**cells)
        _put(ws, row, 2, label, True, _SOFT)
        _put(ws, row, 7, value, True, _INPUT if key in ('overhead', 'margin', 'rate') else _SOFT, number)
        row += 1
    _widths(ws, (6, 52, 12, 10, 16, 12, 18, 28))
    _page(ws, True)

    quote = wb.create_sheet('QUOTATION')
    _title(quote, 'QUOTATION  %s' % data['ref'], 5)
    row = 3
    for label, value in data['info']:
        _put(quote, row, 1, label, True, _SOFT)
        quote.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        quote.merge_cells(start_row=row, start_column=3, end_row=row, end_column=5)
        _put(quote, row, 3, value or None, align='left')
        row += 1
    row += 1
    for col, head in enumerate(('Sl #', 'Description', 'Qty', 'Unit', 'Total Price (%s)' % cur), 1):
        _put(quote, row, col, head, True, _HEAD, align='center', color='FFFFFF')
    quote_rows = [(name, qty, uom, '=%s*%s' % (qty, price)) for name, qty, uom, _cost, price in products]
    if data.get('has_other') or not products:
        rest = '=ESTIMATION!%s' % cells['amount']
        if products:
            rest += '-ESTIMATION!%s' % sold
        quote_rows.append((data['scope'], data['quote_qty'], data['quote_uom'], rest))
    for pos, (name, qty, uom, amount_value) in enumerate(quote_rows, 1):
        row += 1
        for col, value in enumerate((pos, name, qty, uom, amount_value), 1):
            _put(quote, row, col, value, number='#,##0.00' if col == 5 else None)
    for label, key in (('TOTAL AMOUNT', 'amount'), ('VAT (%g%%)' % (data['vat_rate'] * 100), 'vat'),
                       ('TOTAL AMOUNT WITH VAT', 'total')):
        row += 1
        _put(quote, row, 2, label, True, _SOFT)
        _put(quote, row, 5, '=ESTIMATION!%s' % cells[key], True, _SOFT, '#,##0.00')
    row += 2
    for label, value in data['terms']:
        _put(quote, row, 2, label, True, box=False)
        _put(quote, row, 3, value or None, box=False)
        row += 1
    _widths(quote, (6, 60, 14, 12, 22))
    _page(quote)
    budget_sheet(wb, data)
    if data.get('bom'):
        add_bom(wb, data['bom'])
    return wb


# ------------------------------------------------------------------ enquiry register
def enquiry_workbook(sheets):
    """sheets: [(tab name, layout, rows)], rows are dicts with the keys of enquiry_xlsx.LAYOUTS."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, layout, rows in sheets:
        ws = wb.create_sheet(re.sub(r'[\[\]:*?/\\]', '-', name)[:31])
        for pos, (_col, head, _key, width, hidden) in enumerate(LAYOUTS[layout], 1):
            _put(ws, 1, pos, head or None, True, _HEAD, align='center', color='FFFFFF')
            dimension = ws.column_dimensions[get_column_letter(pos)]
            dimension.width, dimension.hidden = width, hidden
        for number, row in enumerate(rows, 2):
            for pos, (_col, _head, key, _width, _hidden) in enumerate(LAYOUTS[layout], 1):
                value = number - 1 if key == 'si' else row.get(key)
                date = isinstance(value, datetime.date)
                _put(ws, number, pos, value or None,
                     number='dd-mmm-yyyy' if date else '#,##0.00' if key == 'amount' else None)
        ws.row_dimensions[1].height = 30
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = 'A1:%s%d' % (get_column_letter(len(LAYOUTS[layout])), max(len(rows) + 1, 1))
        _page(ws, True)
    return to_bytes(wb)
