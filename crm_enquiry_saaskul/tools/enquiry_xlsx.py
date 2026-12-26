"""Layouts of the enquiry monitoring workbook: one definition for reading and for writing it."""
import datetime
import re

from openpyxl.utils import column_index_from_string

_STANDARD = (
    # column, heading, key, width, hidden
    ('A', 'CLASSIFICATION', 'classification', 15, False),
    ('B', 'Division Code', 'division_code', 12, True),
    ('C', 'SI', 'si', 8, False),
    ('D', 'REMARKS', 'remarks', 25, True),
    ('E', '', 'remarks2', 19, True),
    ('F', 'ENQUIRY REF.', 'enquiry_ref', 27, False),
    ('G', 'Sales', 'sales', 12, False),
    ('H', 'Inq. Rcv. Date', 'receive_date', 15, False),
    ('I', 'Sent to Technical', 'technical_date', 12, True),
    ('J', 'Deadline', 'deadline', 18, False),
    ('K', 'CUSTOMER NAME', 'customer', 31, False),
    ('L', 'PROJECT', 'project', 54, False),
    ('M', 'PROJECT LOCATION', 'location', 14, False),
    ('N', 'Category', 'category', 22, False),
    ('O', 'Contact Person', 'contact', 17, False),
    ('P', 'Contact Number', 'phone', 19, False),
    ('Q', 'TENDER / JIH', 'tender', 12, False),
    ('R', 'QUO. REF', 'quotation_ref', 25, False),
    ('S', 'AMOUNT', 'amount', 17, False),
    ('T', 'QUOTATION DATE', 'quotation_date', 21, False),
    ('U', 'Status', 'status', 31, False),
)
_COMPACT = (
    ('A', 'CLASSIFICATION', 'classification', 15, False),
    ('B', 'ENQUIRY REF.', 'enquiry_ref', 27, False),
    ('C', 'Sales', 'sales', 12, False),
    ('D', 'Inq. Rcv. Date', 'receive_date', 15, False),
    ('E', 'Deadline', 'deadline', 18, False),
    ('F', 'CUSTOMER NAME', 'customer', 31, False),
    ('G', 'PROJECT', 'project', 54, False),
    ('H', 'PROJECT LOCATION', 'location', 14, False),
    ('I', 'Category', 'category', 22, False),
    ('J', 'Contact Person', 'contact', 17, False),
    ('K', 'Contact Number', 'phone', 19, False),
    ('L', 'TENDER / JIH', 'tender', 12, False),
    ('M', 'QUO. REF', 'quotation_ref', 25, False),
    ('N', 'AMOUNT', 'amount', 17, False),
    ('O', 'QUOTATION DATE', 'quotation_date', 21, False),
    ('P', 'Status', 'status', 31, False),
)
LAYOUTS = {'standard': _STANDARD, 'compact': _COMPACT}
DATE_KEYS = ('receive_date', 'technical_date', 'deadline', 'quotation_date')
MONTHS = {m: i for i, m in enumerate(
    ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}


def normal_name(name):
    return re.sub(r'[^a-z0-9]', '', str(name or '').lower())


def to_date(value):
    """datetime cell, or text such as 16-Oct--2026 and 16/10/2026. None when it is not a date."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value or '').strip().lower()
    match = re.match(r'(\d{1,2})[\s\-/.]+([a-z]{3,9}|\d{1,2})[\s\-/.]+(\d{4}|\d{2})\b', text)
    if not match:
        return None
    day, month, year = match.groups()
    month = MONTHS.get(month[:3]) if month.isalpha() else int(month)
    try:
        return datetime.date(int(year) + (2000 if len(year) == 2 else 0), month or 0, int(day))
    except ValueError:
        return None


def to_amount(value):
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r'\d[\d,]*(?:\.\d+)?', str(value or ''))
    return float(match.group(0).replace(',', '')) if match else 0.0


def to_text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime('%d-%b-%Y')
    return ' '.join(str(value).split())


def header_row(ws, layout):
    """The row that holds CLASSIFICATION and the customer heading."""
    for row in range(1, 8):
        values = [to_text(cell.value).upper() for cell in ws[row]]
        if 'CLASSIFICATION' in values and any(value.startswith('CUSTOMER') for value in values):
            return row
    return None


def read_sheet(ws, layout):
    """List of dict rows. Text that is not a date in a date column goes to the remarks, nothing is dropped."""
    top = header_row(ws, layout)
    if not top:
        return []
    columns = [(column_index_from_string(col) - 1, head, key) for col, head, key, _w, _h in LAYOUTS[layout]]
    rows = []
    for number, cells in enumerate(ws.iter_rows(min_row=top + 1, values_only=True), top + 1):
        row = {'row': number}
        notes = []
        for index, head, key in columns:
            value = cells[index] if index < len(cells) else None
            if key in DATE_KEYS:
                row[key] = to_date(value)
                if value not in (None, '') and not row[key] and to_text(value) not in ('-', '–'):
                    notes.append('%s: %s' % (head, to_text(value)))
            elif key == 'amount':
                row[key] = to_amount(value)
                if isinstance(value, str) and value.strip() and not re.fullmatch(r'\s*[A-Za-z]{0,3}\s*[\d.,]+\s*[A-Za-z]{0,3}\s*', value):
                    notes.append('%s: %s' % (head, to_text(value)))
            else:
                row[key] = to_text(value)
        if not row.get('customer') and not row.get('project'):
            continue
        row['notes'] = notes
        rows.append(row)
    return rows
