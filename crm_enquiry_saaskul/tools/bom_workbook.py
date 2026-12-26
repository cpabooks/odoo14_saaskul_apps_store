"""BOM and BOM DETAIL tabs of an estimation."""
import io

from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

_THIN = Side(style='thin', color='808080')
_BOX = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_DARK = PatternFill('solid', fgColor='4A4A4A')
_INPUT = PatternFill('solid', fgColor='FFF9DB')
_TOTAL = PatternFill('solid', fgColor='F2F2F2')
_BLOCK = PatternFill('solid', fgColor='D9D9D9')
_GREEN = '008000'
_MONEY = '#,##0.00'
_QTY = '#,##0.00'
WIDTHS = {'A': 14, 'B': 12, 'C': 50, 'D': 12, 'E': 14, 'F': 9, 'G': 14, 'H': 16, 'I': 22, 'J': 3}
KIND_LABEL = {'material': 'Material', 'labour': 'Labour', 'overhead': 'Overhead'}


def _cell(ws, ref, value=None, bold=False, fill=None, number=None, align=None, color=None, size=10, box=True,
          wrap=True):
    cell = ws[ref]
    cell.value = value
    cell.font = Font(name='Arial', size=size, bold=bold, color=color)
    cell.alignment = Alignment(horizontal=align, vertical='center', wrap_text=wrap)
    if fill:
        cell.fill = fill
    if number:
        cell.number_format = number
    if box:
        cell.border = _BOX
    return cell


def _merge(ws, ref, value=None, **style):
    first = ref.split(':')[0]
    ws.merge_cells(ref)
    for row in ws[ref]:
        for cell in row:
            cell.border = _BOX
            if style.get('fill'):
                cell.fill = style['fill']
    return _cell(ws, first, value, **style)


def add_logo(ws, logo, cell):
    if not logo:
        return
    try:
        image = Image(io.BytesIO(logo))
        scale = min(150 / image.width, 80 / image.height, 1)
        image.width, image.height = int(image.width * scale), int(image.height * scale)
        ws.add_image(image, cell)
    except Exception:  # noqa: BLE001 - a logo the library cannot read is left out, the file still opens
        pass


def _header(ws, data, title):
    """Rows 1-9: logo, title, form box and the project block."""
    for col, width in WIDTHS.items():
        ws.column_dimensions[col].width = width
    _merge(ws, 'A1:B5')
    add_logo(ws, data.get('logo'), 'A1')
    _merge(ws, 'C1:G5', '%s\n%s' % (data['company'], title),
           bold=True, size=13, align='center')
    for row, text in enumerate(data['form'], 1):
        _merge(ws, 'H%d:I%d' % (row, row), text, bold=row == 1, align='center')
    cur = data['currency']
    for row, (left, value, right, other) in enumerate((
            ('Client Name:', data['client'], 'Tech Ref No:', data['ref']),
            ('Project Name:', data['project'], 'Date:', data['date']),
            ('LPO NO:', data['lpo'], 'Revision:', data['revision']),
            ('SO NO:', data['so'], None, None)), 6):
        _cell(ws, 'A%d' % row, left, bold=True, box=False)
        _merge(ws, 'B%d:D%d' % (row, row), value or None, color=_GREEN, fill=_INPUT if row >= 8 else None)
        if right:
            _cell(ws, 'E%d' % row, right, bold=True, box=False)
            _merge(ws, 'G%d:I%d' % (row, row), other, color=_GREEN, align='left',
                   number='dd-mmm-yyyy' if right == 'Date:' else None)
    for row in range(1, 6):
        ws.row_dimensions[row].height = 18
    return cur


def _section(ws, row, text):
    _merge(ws, 'A%d:I%d' % (row, row), text, bold=True, fill=_DARK, color='FFFFFF', size=11)
    ws.row_dimensions[row].height = 20


def _heads(ws, row, heads, merge_cd=True):
    for col, head in heads:
        if merge_cd and col == 'C':
            _merge(ws, 'C%d:D%d' % (row, row), head, bold=True, fill=_DARK, color='FFFFFF', align='center')
        else:
            _cell(ws, '%s%d' % (col, row), head, bold=True, fill=_DARK, color='FFFFFF', align='center')
    ws.row_dimensions[row].height = 30


def _summary(ws, row, items, title, qty_head, price_head, total_label, cur):
    _section(ws, row, title)
    row += 1
    _heads(ws, row, (('A', 'SI.NO'), ('B', 'Item Code'), ('C', 'Description'), ('E', qty_head), ('F', 'Unit'),
                     ('G', price_head % cur), ('H', 'Total Cost (%s)' % cur), ('I', 'Remarks')))
    first = row + 1
    for pos, item in enumerate(items, 1):
        row += 1
        _cell(ws, 'A%d' % row, pos, align='center')
        _cell(ws, 'B%d' % row, item['code'] or None)
        _merge(ws, 'C%d:D%d' % (row, row), item['description'])
        _cell(ws, 'E%d' % row, item['qty'], number=_QTY, align='center')
        _cell(ws, 'F%d' % row, item['uom'] or None, align='center')
        _cell(ws, 'G%d' % row, item['price'], number=_MONEY, align='center', color=_GREEN)
        _cell(ws, 'H%d' % row, '=E%d*G%d' % (row, row), number=_MONEY, align='center', bold=True)
        _cell(ws, 'I%d' % row, None)
    row += 1
    _merge(ws, 'A%d:G%d' % (row, row), total_label % cur, bold=True, fill=_TOTAL, align='right')
    _cell(ws, 'H%d' % row, '=SUM(H%d:H%d)' % (first, row - 1) if items else 0, bold=True, fill=_TOTAL,
          number=_MONEY, align='center')
    return row + 2


def bom_detail_sheet(wb, data):
    """One block per final product: materials, labour and overhead for one unit, as in BOM DETAIL."""
    ws = wb.create_sheet('BOM DETAIL')
    cur = _header(ws, data, 'Bill Of Materials - Detail per Final Product')
    row = 10
    cost_cells = []
    for block in data['details']:
        _merge(ws, 'A%d:I%d' % (row, row), block['name'], bold=True, fill=_BLOCK, size=11)
        row += 1
        _heads(ws, row, (('A', 'SI.NO'), ('B', 'Item Code'), ('C', 'Description'), ('D', 'Type'),
                         ('E', 'Qty for One Unit'), ('F', 'Unit'), ('G', 'Unit Price'), ('H', 'Total'),
                         ('I', 'Total Quantity')), merge_cd=False)
        ranges = {}
        for pos, line in enumerate(block['rows'], 1):
            row += 1
            ranges.setdefault(line['kind'], []).append(row)
            _cell(ws, 'A%d' % row, pos, align='center')
            _cell(ws, 'B%d' % row, line['code'] or None)
            _cell(ws, 'C%d' % row, line['description'])
            _cell(ws, 'D%d' % row, KIND_LABEL[line['kind']], align='center')
            _cell(ws, 'E%d' % row, line['qty'], number=_QTY, align='center', fill=_INPUT)
            _cell(ws, 'F%d' % row, line['uom'] or None, align='center')
            _cell(ws, 'G%d' % row, line['price'], number=_MONEY, align='center', fill=_INPUT, color=_GREEN)
            _cell(ws, 'H%d' % row, '=E%d*G%d' % (row, row), number=_MONEY, align='center')
            _cell(ws, 'I%d' % row, None, number=_QTY, align='center')  # filled once the quantity row is known

        def total(kind):
            rows = ranges.get(kind)
            return '=SUM(H%d:H%d)' % (rows[0], rows[-1]) if rows else 0

        sums = {}
        for label, key, value in (('Material cost per unit (%s)' % cur, 'material', total('material')),
                                  ('Labour cost per unit (%s)' % cur, 'labour', total('labour'))):
            row += 1
            sums[key] = 'H%d' % row
            _merge(ws, 'A%d:G%d' % (row, row), label, bold=True, fill=_TOTAL, align='right')
            _cell(ws, 'H%d' % row, value, bold=True, fill=_TOTAL, number=_MONEY, align='center')
        row += 1
        _merge(ws, 'A%d:F%d' % (row, row), 'Overhead (%% of material and labour%s)' % (
            ' + other overheads' if ranges.get('overhead') else ''), bold=True, fill=_TOTAL, align='right')
        _cell(ws, 'G%d' % row, block['overhead_pct'], fill=_INPUT, number='0%', align='center', bold=True)
        fixed = total('overhead')
        fixed = fixed[1:] if isinstance(fixed, str) else fixed
        _cell(ws, 'H%d' % row, '=(%s+%s)*G%d+%s' % (sums['material'], sums['labour'], row, fixed), bold=True,
              fill=_TOTAL, number=_MONEY, align='center')
        sums['overhead'] = 'H%d' % row
        row += 1
        _merge(ws, 'A%d:G%d' % (row, row), 'Cost per unit (%s)' % cur, bold=True, fill=_TOTAL, align='right')
        _cell(ws, 'H%d' % row, '=%s+%s+%s' % (sums['material'], sums['labour'], sums['overhead']), bold=True,
              fill=_TOTAL, number=_MONEY, align='center')
        unit_ref = 'H%d' % row
        row += 1
        _merge(ws, 'A%d:F%d' % (row, row), 'Quantity (%s)' % (block['uom'] or 'Nos'), bold=True, fill=_TOTAL,
               align='right')
        _cell(ws, 'G%d' % row, block['qty'], fill=_INPUT, number=_QTY, align='center', bold=True)
        _cell(ws, 'H%d' % row, None, fill=_TOTAL)
        qty_ref = 'G%d' % row
        for line_row in [r for rows in ranges.values() for r in rows]:
            ws['I%d' % line_row].value = '=E%d*%s' % (line_row, qty_ref)
        row += 1
        _merge(ws, 'A%d:G%d' % (row, row), 'Total cost (%s)' % cur, bold=True, fill=_TOTAL, align='right')
        _cell(ws, 'H%d' % row, '=%s*%s' % (unit_ref, qty_ref), bold=True, fill=_TOTAL, number=_MONEY,
              align='center')
        cost_cells.append((unit_ref, qty_ref))
        row += 2
    _footer(ws, row, data)
    _page(ws)
    return cost_cells


def bom_sheet(wb, data, cost_cells):
    """BOM - Entire Project: 1. components, 2. labour, 3. list of final products."""
    ws = wb.create_sheet('BOM', 0)
    cur = _header(ws, data, 'Bill Of Materials - Entire Project')
    row = _summary(ws, 11, data['components'], '1. COMPONENTS', 'Total Material Quantity', 'Unit Price (%s)',
                   'Total Material Cost (%s) - excl. labour and overhead', cur)
    if data['labour']:
        row = _summary(ws, row, data['labour'], '2. LABOUR', 'Total Hours / Qty', 'Rate (%s)',
                       'Total Labour Cost (%s)', cur)
    if data['overheads']:
        row = _summary(ws, row, data['overheads'], '%d. OTHER OVERHEADS' % (3 if data['labour'] else 2),
                       'Total Qty', 'Unit Price (%s)', 'Total Other Overheads (%s)', cur)
    number = 2 + bool(data['labour']) + bool(data['overheads'])
    _section(ws, row, '%d. LIST OF FINAL PRODUCTS' % number)
    row += 1
    _heads(ws, row, (('A', 'SI.NO'), ('B', 'Item Code'), ('C', 'Description'), ('E', 'QTY'), ('F', 'Unit'),
                     ('G', 'Unit Price (%s)' % cur), ('H', 'Total Price (%s)' % cur), ('I', 'Remarks')))
    first = row + 1
    for pos, (block, (unit_ref, qty_ref)) in enumerate(zip(data['details'], cost_cells), 1):
        row += 1
        _cell(ws, 'A%d' % row, pos, align='center')
        _cell(ws, 'B%d' % row, block['code'] or None)
        _merge(ws, 'C%d:D%d' % (row, row), block['name'])
        _cell(ws, 'E%d' % row, "='BOM DETAIL'!%s" % qty_ref, number=_QTY, align='center')
        _cell(ws, 'F%d' % row, block['uom'] or None, align='center')
        _cell(ws, 'G%d' % row, "='BOM DETAIL'!%s" % unit_ref, number=_MONEY, align='center', color=_GREEN)
        _cell(ws, 'H%d' % row, '=E%d*G%d' % (row, row), number=_MONEY, align='center', bold=True)
        _cell(ws, 'I%d' % row, block['remarks'] or None)
    last = row
    row += 1
    _merge(ws, 'A%d:D%d' % (row, row), 'Total Number Of Products', bold=True, fill=_TOTAL, align='right')
    _cell(ws, 'E%d' % row, '=SUM(E%d:E%d)' % (first, last) if data['details'] else 0, bold=True, fill=_TOTAL,
          number=_QTY, align='center')
    for col in 'FGHI':
        _cell(ws, '%s%d' % (col, row), None, fill=_TOTAL)
    row += 1
    _merge(ws, 'A%d:G%d' % (row, row), 'Total Budget Value - Cost (%s)' % cur, bold=True, fill=_TOTAL, align='right')
    _cell(ws, 'H%d' % row, '=SUM(H%d:H%d)' % (first, last) if data['details'] else 0, bold=True, fill=_TOTAL,
          number=_MONEY, align='center')
    row += 1
    _merge(ws, 'A%d:G%d' % (row, row), 'Margin on cost', bold=True, fill=_TOTAL, align='right')
    _cell(ws, 'H%d' % row, data['margin_pct'], bold=True, fill=_TOTAL, number='0.00%', align='center')
    row += 1
    _merge(ws, 'A%d:G%d' % (row, row), 'Total Selling Value - excl. VAT (%s)' % cur, bold=True, fill=_TOTAL,
           align='right')
    _cell(ws, 'H%d' % row, data['selling'], bold=True, fill=_TOTAL, number=_MONEY, align='center')
    row += 2
    for text in ('*Quantities are per unit of the final product x quantity of the final product.',
                 '*Ref: Quotation %s (%s).' % (data['quotation_ref'], data['project'] or '-'),
                 '*Selling prices are rounded up per unit, as in the quotation.'):
        _merge(ws, 'A%d:I%d' % (row, row), text, size=9, box=False)
        for cells in ws['A%d:I%d' % (row, row)]:
            for cell in cells:
                cell.border = Border()
        row += 1
    _footer(ws, row + 1, data)
    _page(ws)
    return ws


def _footer(ws, row, data):
    _cell(ws, 'A%d' % row, 'Prepared By:', bold=True, box=False)
    _cell(ws, 'D%d' % row, data['prepared_by'] or None, box=False, wrap=False)


def _page(ws):
    ws.sheet_view.showGridLines = False
    ws.page_setup.paperSize = 9
    ws.page_setup.orientation = 'portrait'
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = None
    ws.print_area = 'A1:I%d' % ws.max_row


def add_bom(wb, data):
    """BOM first, BOM DETAIL second; the final product prices of BOM come from BOM DETAIL."""
    cost_cells = bom_detail_sheet(wb, data)
    bom_sheet(wb, data, cost_cells)
    wb.move_sheet('BOM DETAIL', offset=1 - wb.sheetnames.index('BOM DETAIL'))
