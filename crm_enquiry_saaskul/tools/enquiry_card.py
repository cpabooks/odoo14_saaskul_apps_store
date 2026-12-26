"""PNG copy of the enquiry message, to paste in WhatsApp."""
import io
import os

import reportlab
from PIL import Image, ImageDraw, ImageFont


def _font(size, bold=False):
    name = 'VeraBd.ttf' if bold else 'Vera.ttf'
    path = os.path.join(os.path.dirname(reportlab.__file__), 'fonts', name)
    return ImageFont.truetype(path, size) if os.path.exists(path) else ImageFont.load_default()


def _text_len(draw, text, font):
    if hasattr(draw, 'textlength'):
        return draw.textlength(text, font=font)
    return draw.textsize(text, font=font)[0]


def _wrap(draw, text, font, width):
    lines = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for word in words:
            trial = (cur + " " + word).strip()
            if _text_len(draw, trial, font) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def _rect(draw, box, fill=None, outline=None, radius=0, width=1):
    if radius and hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle(box, fill=fill, outline=outline, width=width)


def render_enquiry_card(title, greeting, sub_lines, intro, box_title, rows, closing, sign_lines, color="#7c3aed"):
    """-> PNG bytes."""
    s = 2
    width = 600 * s
    pad = 26 * s
    text_w = width - 2 * pad
    ink = (17, 24, 39)
    muted = (100, 116, 139)
    head_bg = (238, 243, 250)
    border = (226, 232, 240)
    teal = (31, 56, 100)

    f_title = _font(17 * s, bold=True)
    f_text = _font(14 * s)
    f_bold = _font(14 * s, bold=True)
    f_box = _font(15 * s, bold=True)
    lh = 22 * s
    gap = 10 * s

    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    box_pad = 20 * s
    inner_w = text_w - 2 * box_pad - 4 * s
    label_w = max([int(_text_len(probe, l, f_text)) for l, v in rows] or [0]) + 14 * s
    label_w = min(label_w, int(inner_w * 0.5))
    value_w = inner_w - label_w

    t_lines = _wrap(probe, title, f_title, text_w)
    g_lines = _wrap(probe, greeting, f_text, text_w)
    sub = [ln for ln in sub_lines if ln]
    i_lines = _wrap(probe, intro, f_text, text_w)
    table = [(label, _wrap(probe, value or "-", f_bold, value_w) or ["-"]) for label, value in rows]
    c_lines = _wrap(probe, closing, f_text, text_w)
    s_lines = [ln for ln in sign_lines if ln]

    head_h = 42 * s
    row_lh = 26 * s
    box_h = head_h + 10 * s + sum(len(v) * row_lh for _l, v in table) + 10 * s
    height = (6 * s + pad + len(t_lines) * 26 * s + gap + 6 * s
              + len(g_lines) * lh + len(sub) * lh + gap
              + len(i_lines) * lh + gap
              + box_h + gap * 2
              + len(c_lines) * lh + gap
              + len(s_lines) * lh + pad)

    img = Image.new("RGB", (width, height), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 6 * s], fill=teal)
    y = 6 * s + pad
    for line in t_lines:
        d.text((pad, y), line, font=f_title, fill=ink)
        y += 26 * s
    y += 4 * s
    d.line([pad, y, width - pad, y], fill=border, width=s)
    y += gap + 2 * s
    for line in g_lines:
        d.text((pad, y), line, font=f_text, fill=ink)
        y += lh
    for line in sub:
        d.text((pad, y), line, font=f_bold, fill=ink)
        y += lh
    y += gap
    for line in i_lines:
        if line:
            d.text((pad, y), line, font=f_text, fill=ink)
        y += lh
    y += gap

    # Enquiry Details box
    x0, x1 = pad, width - pad
    _rect(d, [x0, y, x1, y + box_h], fill=(255, 255, 255), outline=border, radius=8 * s, width=s)
    _rect(d, [x0 + s, y + s, x1 - s, y + head_h], fill=head_bg)
    d.line([x0 + s, y + head_h, x1 - s, y + head_h], fill=border, width=s)
    d.rectangle([x0, y, x0 + 4 * s, y + box_h], fill=color)
    d.text((x0 + box_pad, y + 12 * s), box_title, font=f_box, fill=color)
    ry = y + head_h + 10 * s
    for label, vals in table:
        d.text((x0 + box_pad, ry + 2 * s), label, font=f_text, fill=muted)
        for val in vals:
            d.text((x0 + box_pad + label_w, ry + 2 * s), val, font=f_bold, fill=ink)
            ry += row_lh
    y += box_h + gap * 2

    for line in c_lines:
        if line:
            d.text((pad, y), line, font=f_text, fill=ink)
        y += lh
    y += gap
    for index, line in enumerate(s_lines):
        font = f_bold if index == 1 else f_text
        fill = teal if line.startswith("http") else ink
        d.text((pad, y), line, font=font, fill=fill)
        y += lh

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
