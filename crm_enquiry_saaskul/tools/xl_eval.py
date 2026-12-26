"""Small evaluator for the formulas of the door calculator workbook.

Used to give a downloaded workbook its calculated values: a single tab has no other sheets to read from, and Excel's
Protected View and phone previews show the stored values without recalculating. Only the functions used by that
workbook are known; anything else raises, it is never guessed."""
import datetime
import math
import re

from openpyxl.utils import column_index_from_string

_REF = r"(?:'([^']+)'|([A-Za-z_]+))?(!)?\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?"
_TOKEN = re.compile(r'"(?:[^"]|"")*"|(?<![A-Za-z0-9_])(?:(?:\'[^\']+\'|[A-Za-z_]+)!)?\$?[A-Z]{1,3}\$?\d+'
                    r'(?::\$?[A-Z]{1,3}\$?\d+)?(?![A-Za-z0-9(])')
_LEX = re.compile(r'\s*(?:(?P<str>"(?:[^"]|"")*")|(?P<ref>\{\d+\})|(?P<num>\d+\.?\d*)|(?P<name>[A-Z][A-Z0-9.]*)'
                  r'|(?P<op><>|<=|>=|[-+*/&=<>(),]))')


class XlError(Exception):
    pass


def _num(value):
    if value is None or value == '':
        if value == '':
            raise XlError('#VALUE!')
        return 0.0
    if isinstance(value, datetime.datetime):
        return (value - datetime.datetime(1899, 12, 30)).total_seconds() / 86400.0
    if isinstance(value, str):
        raise XlError('#VALUE!')
    return value


def _text(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'TRUE' if value else 'FALSE'
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else '%.12g' % value
    if isinstance(value, datetime.datetime):
        return _text(_num(value))
    return value


def _equal(left, right):
    if left is None or right is None:
        other = right if left is None else left
        return other is None or other == '' or (not isinstance(other, str) and other == 0)
    if isinstance(left, str) != isinstance(right, str):
        return False
    return left.lower() == right.lower() if isinstance(left, str) else left == right


def _compare(op, left, right):
    if isinstance(left, list):
        return [_compare(op, item, right) for item in left]
    if op == '=':
        return _equal(left, right)
    if op == '<>':
        return not _equal(left, right)
    if isinstance(left, str) or isinstance(right, str):
        # text sorts after every number
        left = (1, left.lower()) if isinstance(left, str) else (0, _num(left))
        right = (1, right.lower()) if isinstance(right, str) else (0, _num(right))
    else:
        left, right = _num(left), _num(right)
    return {'<': left < right, '>': left > right, '<=': left <= right, '>=': left >= right}[op]


def _math(op, left, right):
    if isinstance(left, list):
        others = right if isinstance(right, list) else [right] * len(left)
        return [_math(op, a, b) for a, b in zip(left, others)]
    left, right = _num(left), _num(right)
    if op == '+':
        return left + right
    if op == '-':
        return left - right
    if op == '*':
        return left * right
    if not right:
        raise XlError('#DIV/0!')
    return left / right


def _numbers(args):
    for arg in args:
        for value in arg if isinstance(arg, list) else [arg]:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                yield value


def _fmt(value, pattern):
    if pattern == '0.0':
        return '%.1f' % (math.floor(_num(value) * 10 + 0.5) / 10)
    if pattern == 'dd.mm.yyyy':
        if not isinstance(value, datetime.datetime):
            value = datetime.datetime(1899, 12, 30) + datetime.timedelta(days=_num(value))
        return value.strftime('%d.%m.%Y')
    raise NotImplementedError('TEXT format %s' % pattern)


def _lookup(key, values):
    for pos, value in enumerate(values):
        if value is not None and _equal(value, key):
            return pos
    raise XlError('#N/A')


class Workbook:
    def __init__(self, wb):
        self.wb = wb
        self.cells = {}
        self.compiled = {}
        self.refs = {}
        for ws in wb.worksheets:
            for row in ws._cells.values():
                value = row.value
                if value is not None:
                    self.cells[(ws.title, row.row, row.column)] = value
        self.done = {}

    # -------------------------------------------------------------- cells
    def value(self, sheet, row, col):
        key = (sheet, row, col)
        if key in self.done:
            result = self.done[key]
            if isinstance(result, XlError):
                raise result
            return result
        raw = self.cells.get(key)
        raw = getattr(raw, 'text', raw)  # array formula of one cell
        if not (isinstance(raw, str) and raw.startswith('=')):
            return raw
        try:
            result = self._formula(sheet, raw)(key)
        except XlError as error:
            self.done[key] = error
            raise
        self.done[key] = result
        return result

    def safe_value(self, sheet, row, col):
        try:
            return self.value(sheet, row, col)
        except XlError as error:
            return str(error)

    def _range(self, ref):
        sheet, row, col, row2, col2 = ref
        if row2 is None:
            return self.value(sheet, row, col)
        return [self.value(sheet, r, c) for r in range(row, row2 + 1) for c in range(col, col2 + 1)]

    # -------------------------------------------------------------- formulas
    def _formula(self, sheet, raw):
        refs = []

        def swap(match):
            token = match.group(0)
            if token.startswith('"'):
                return token
            body, name = token, sheet
            if '!' in token:
                name, body = token.rsplit('!', 1)
                name = name.strip("'")
            found = re.match(r'([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$', body.replace('$', ''))
            first, row, last, row2 = found.groups()
            refs.append((name, int(row), column_index_from_string(first), int(row2) if row2 else None,
                         column_index_from_string(last) if last else None))
            return '{%d}' % (len(refs) - 1)

        shape = _TOKEN.sub(swap, raw[1:])
        if shape not in self.compiled:
            self.compiled[shape] = _Parser(shape).parse()
        node = self.compiled[shape]
        return lambda key: node(self, refs, key)


class _Parser:
    """Formula text to nested functions node(book, refs, cell). IF and IFERROR only run the branch they need."""

    def __init__(self, text):
        self.tokens = []
        pos, text = 0, text.rstrip()
        while pos < len(text):
            match = _LEX.match(text, pos)
            if not match:
                raise NotImplementedError('Formula %s' % text)
            self.tokens.append((match.lastgroup, match.group(match.lastgroup)))
            pos = match.end()
        self.pos = 0

    def parse(self):
        node = self._compare()
        if self.pos != len(self.tokens):
            raise NotImplementedError('Formula after %s' % (self.tokens[:self.pos],))
        return node

    def _peek(self, *ops):
        return self.pos < len(self.tokens) and self.tokens[self.pos][0] == 'op' and self.tokens[self.pos][1] in ops

    def _next(self):
        self.pos += 1
        return self.tokens[self.pos - 1]

    def _binary(self, ops, operand, make):
        left = operand()
        while self._peek(*ops):
            op = self._next()[1]
            left = make(op, left, operand())
        return left

    def _compare(self):
        return self._binary(('=', '<>', '<', '>', '<=', '>='), self._concat,
                            lambda op, a, b: lambda *x: _compare(op, a(*x), b(*x)))

    def _concat(self):
        return self._binary(('&',), self._sum, lambda op, a, b: lambda *x: _text(a(*x)) + _text(b(*x)))

    def _sum(self):
        return self._binary(('+', '-'), self._product, lambda op, a, b: lambda *x: _math(op, a(*x), b(*x)))

    def _product(self):
        return self._binary(('*', '/'), self._unary, lambda op, a, b: lambda *x: _math(op, a(*x), b(*x)))

    def _unary(self):
        if self._peek('-', '+'):
            sign = -1 if self._next()[1] == '-' else 1
            node = self._unary()
            return lambda *x: sign * _num(node(*x))
        kind, token = self._next()
        if kind == 'str':
            text = token[1:-1].replace('""', '"')
            return lambda *x: text
        if kind == 'num':
            number = float(token) if '.' in token else int(token)
            return lambda *x: number
        if kind == 'ref':
            index = int(token[1:-1])
            return lambda book, refs, key: book._range(refs[index])
        if kind == 'name':
            if token in ('TRUE', 'FALSE') and not self._peek('('):
                return lambda *x: token == 'TRUE'
            return self._function(token)
        if token == '(':
            node = self._compare()
            self._next()
            return node
        raise NotImplementedError('Formula token %s' % token)

    def _function(self, name):
        self._next()  # (
        args = []
        while not self._peek(')'):
            args.append(self._compare())
            if self._peek(','):
                self._next()
        self._next()
        if name == 'IF':
            test, yes = args[0], args[1]
            no = args[2] if len(args) > 2 else lambda *x: False
            return lambda *x: yes(*x) if test(*x) else no(*x)
        if name in ('IFERROR', 'ISNA', 'ISNUMBER'):
            def guarded(*x):
                try:
                    value = args[0](*x)
                except XlError as error:
                    if name == 'IFERROR':
                        return args[1](*x)
                    return name == 'ISNA' and str(error) == '#N/A'
                if name == 'IFERROR':
                    return value
                return name == 'ISNUMBER' and isinstance(value, (int, float, datetime.datetime))
            return guarded
        if name == 'ROW':
            return lambda book, refs, key: key[1]
        if name == 'VLOOKUP':
            def vlookup(book, refs, key):
                wanted, column = args[0](book, refs, key), int(args[2](book, refs, key))
                table, width = args[1](book, refs, key), args[1].width(refs)
                return table[_lookup(wanted, table[::width]) * width + column - 1]
            args[1] = _Table(args[1], self._last_ref_of(args[1]))
            return vlookup
        function = getattr(_Functions, name.lower() + '_', None)
        if not function:
            raise NotImplementedError('Function %s' % name)
        return lambda *x: function(*[arg(*x) for arg in args])

    def _last_ref_of(self, node):
        return node.__closure__[0].cell_contents


class _Table:
    """A lookup table argument that also knows its number of columns."""

    def __init__(self, node, index):
        self.node, self.index = node, index

    def __call__(self, *x):
        return self.node(*x)

    def width(self, refs):
        _sheet, _row, col, _row2, col2 = refs[self.index]
        return col2 - col + 1


class _Functions:
    def or_(*args):
        return any(args)

    def and_(*args):
        return all(args)

    def not_(value):
        return not value

    def n_(value):
        return value if isinstance(value, (int, float)) else 0

    def int_(value):
        return math.floor(_num(value))

    def min_(*args):
        return min(_numbers(args), default=0)

    def max_(*args):
        return max(_numbers(args), default=0)

    def sum_(*args):
        return math.fsum(_numbers(args))

    def round_(value, digits):
        scale = 10 ** int(digits)
        value = _num(value) * scale
        return math.copysign(math.floor(abs(value) + 0.5), value) / scale

    def roundup_(value, digits):
        scale = 10 ** int(digits)
        value = _num(value) * scale
        return math.copysign(math.ceil(round(abs(value), 9)), value) / scale

    def text_(value, pattern):
        return _fmt(value, pattern)

    def char_(code):
        return chr(int(code))

    def mid_(text, start, length):
        return _text(text)[int(start) - 1:int(start) - 1 + int(length)]

    def substitute_(text, old, new):
        return _text(text).replace(old, new)

    def counta_(values):
        return sum(value is not None for value in values)

    def countif_(values, wanted):
        return sum(value is not None and _equal(value, wanted) for value in values)

    def sumif_(values, wanted, amounts):
        return math.fsum(_numbers([[b for a, b in zip(values, amounts) if a is not None and _equal(a, wanted)]]))

    def sumproduct_(values):
        return math.fsum(_num(value) for value in values)

    def match_(wanted, values, _exact):
        return _lookup(wanted, values) + 1
