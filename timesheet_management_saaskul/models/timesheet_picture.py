# -*- coding: utf-8 -*-
"""PNG of an employee's month for WhatsApp: seven columns, Sunday first."""
import io
import os
from datetime import timedelta
from functools import lru_cache

SCALE = 4  # sharp on a phone and when zoomed
HEADS = (
    ('Sun', (255, 112, 67)), ('Mon', (30, 136, 229)), ('Tue', (0, 150, 136)), ('Wed', (142, 36, 170)),
    ('Thu', (3, 155, 229)), ('Fri', (67, 160, 71)), ('Sat', (233, 30, 99)),
)
RED, BLUE = (192, 0, 0), (13, 71, 161)


@lru_cache(maxsize=64)
def _font(size):
    import PIL
    from PIL import ImageFont
    options = {}
    if int(PIL.__version__.split('.')[0]) < 9:
        # The Raqm engine of old versions can crash the server process
        options['layout_engine'] = ImageFont.LAYOUT_BASIC
    for path in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                 '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'):
        if os.path.isfile(path):
            return ImageFont.truetype(path, size, **options)
    return ImageFont.load_default()


def _width(draw, text, font):
    if hasattr(draw, 'textlength'):
        return int(draw.textlength(text, font=font)) + 1
    return font.getsize(text)[0]  # old Pillow of the servers


def _mix(color, tint, part):
    return tuple(min(255, int(a * (1 - part) + b * part)) for a, b in zip(color, tint))


def employee_month_picture(code, name, desig, month, total, days):
    """``days``: [{'date', 'display', 'leave', 'off'}] of the month."""
    from PIL import Image, ImageDraw
    s = SCALE
    pad, col_w, head_h, cell_h, banner_h = 8 * s, 26 * s, 13 * s, 22 * s, 28 * s
    lookup = {day['date']: day for day in days}
    first, last = min(lookup), max(lookup)
    cursor = first - timedelta(days=(first.weekday() + 1) % 7)
    weeks = []
    while cursor <= last:
        weeks.append([lookup.get(cursor + timedelta(days=i)) for i in range(7)])
        cursor += timedelta(days=7)
    width = pad * 2 + col_w * 7
    image = Image.new('RGB', (width, banner_h + pad * 2 + head_h + s + cell_h * len(weeks)), (245, 250, 252))
    draw = ImageDraw.Draw(image)

    def fit(text):
        size = 8 * s
        while size > 4 * s and _width(draw, text, _font(size)) > width - pad * 2:
            size -= 1
        return _font(size)

    def centre(x, y, text, color, font):
        draw.text((x + max((col_w - _width(draw, text, font)) // 2, 1), y), text, fill=color, font=font)

    draw.rectangle([0, 0, width, banner_h // 2], fill=(0, 137, 123))
    draw.rectangle([0, banner_h // 2, width, banner_h], fill=(0, 121, 107))
    title = name if code and name.startswith(code) else ('%s  %s' % (code, name)).strip()
    draw.text((pad, 4 * s), title, fill=(255, 236, 179), font=fit(title))
    meta = '  ·  '.join(part for part in (month, desig, '%s hrs' % total) if part)
    draw.text((pad, 15 * s), meta, fill=(224, 247, 250), font=fit(meta))

    small, normal = _font(8 * s), _font(9 * s)
    y = banner_h + pad
    for index, (label, color) in enumerate(HEADS):
        x = pad + index * col_w
        draw.rectangle([x, y, x + col_w, y + head_h], fill=color, outline=(255, 255, 255))
        centre(x, y + (head_h - 8 * s) // 2, label, (255, 255, 255), small)
    y += head_h + s
    for week in weeks:
        for index, day in enumerate(week):
            x = pad + index * col_w
            text = (day or {}).get('display') or ''
            number_color = text_color = (97, 97, 97)
            if not day:
                fill = (238, 242, 245)
            elif day['leave']:
                fill, number_color, text_color = (255, 235, 238), RED, RED
            else:
                if day['off']:
                    fill, number_color, text_color = (227, 242, 253), BLUE, BLUE
                elif text:
                    fill, number_color, text_color = (232, 245, 233), (27, 94, 32), (17, 17, 17)
                else:
                    fill = (250, 250, 250)
                if index == 0:
                    fill = _mix(fill, (255, 243, 224), 0.65)
                elif index == 6:
                    fill = _mix(fill, (252, 228, 236), 0.55)
            draw.rectangle([x, y, x + col_w, y + cell_h], fill=fill, outline=(207, 216, 220))
            if text:
                # A day without time is left blank
                centre(x, y + s, str(day['date'].day), number_color, small)
                centre(x, y + 10 * s, text, text_color, normal if len(text) < 5 else small)
        y += cell_h
    buffer = io.BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()
