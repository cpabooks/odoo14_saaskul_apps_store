"""Door price calculation. Same formulas as the door calculator workbook
(sheet DOOR SCHEDULE, columns S to BJ). Keys are the column letters of that sheet."""
import math


def round_up(value, step=1.0):
    """Excel ROUNDUP(value / step, 0) * step, without float noise."""
    step = step or 1.0
    return math.ceil(round(value / step, 6)) * step


def infill_rates(rate):
    """code -> (material rate, sqm covered by one unit, cost per sqm with glue)."""
    glue = rate['glue_per_sqm'] * rate['glue']
    area = rate['honeycomb_area'] or 1.0
    return {
        'Honeycomb': (rate['honeycomb'], area, rate['honeycomb'] / area + glue),
        'Rockwool': (rate['rockwool'], 1.0, rate['rockwool'] + glue),
        'Polyurethane': (rate['polyurethane'], 1.0, rate['polyurethane'] + glue),
    }


def door_cost(door, rate, install=True):
    """door: width, height, leaves, qty, frame, jamb, frame_thk, leaf_thk, infill, fire, stc, vision, hs, extras.
    rate: enquiry.door.rate._values(). Returns a dict of column letter -> value."""
    W, H = door['width'], door['height']
    leaves = door['leaves'] or 1
    qty = door['qty'] or 0.0
    opt = rate['options']
    sheet_len = H + rate['sheet_allowance']
    gi = rate['density'] * rate['gi']
    coil_a, coil_b = rate['coil_a'], rate['coil_b'] or 0.0
    r = {}
    r['X'] = ((W - 10) + (H - 5) * 2) / 1000.0
    width_less = rate['leaf_w_single'] if leaves == 1 else rate['leaf_w_double']
    r['Y'] = (W - width_less) * (H - rate['leaf_h']) / 1000000.0
    profile = opt['frame'].get(door['frame'])
    r['Z'] = profile + (door['jamb'] or 0.0) if profile is not None else 0.0
    r['AA'] = int(coil_a / r['Z']) if r['Z'] > 0 else 0
    r['AB'] = int(coil_b / r['Z']) if coil_b > 0 and r['Z'] > 0 else 0
    head = 1.0 / int(sheet_len / W) if sheet_len >= W else math.ceil(W / sheet_len)
    r['AC'] = 2.0 / int(sheet_len / H) + head
    options = []
    for coil, pieces in ((coil_a, r['AA']), (coil_b, r['AB'])):
        if pieces > 0:
            options.append(coil / 1000.0 * sheet_len / 1000.0 * door['frame_thk'] * gi / pieces * r['AC'])
    r['AD'] = min(options) if options else 0.0
    r['AE'] = (r['Z'] / 1000.0 * r['X'] * rate['powder_frame'] * rate['powder']
               + rate['reinf_frame'] * rate['reinforcement'] + rate['consumables'] + rate['caps_qty'] * rate['caps'])
    r['AF'] = r['AD'] + r['AE']
    stop = 2 * rate['frame_stop']
    if leaves == 1:
        r['AG'] = W - (stop + rate['clear_single']) + rate['leaf_bend']
    else:
        r['AG'] = (W - (stop + rate['clear_double'])) / 2.0 + rate['leaf_bend']
    r['AH'] = coil_a if r['AG'] <= coil_a else (coil_b if coil_b > 0 and r['AG'] <= coil_b else 0.0)
    r['AI'] = r['AH'] / 1000.0 * sheet_len / 1000.0 * door['leaf_thk'] * gi * 2 * leaves
    infills = infill_rates(rate)
    infill = infills.get(door['infill'])
    r['AJ'] = r['Y'] * (infill[2] if infill else 0.0)
    r['AK'] = (r['Y'] * rate['powder_leaf'] * rate['powder']
               + leaves * (rate['reinf_leaf'] * rate['reinforcement'] + rate['consumables']))
    r['AL'] = r['AI'] + r['AJ'] + r['AK']
    r['AM'] = leaves * opt['infill'].get(door['infill'], 0.0)
    rated = door['fire'] not in (False, None, '', '-')
    r['AN'] = rate['fire_label'] * (1 + leaves) if rated else 0.0
    r['AO'] = opt['stc'].get(door['stc'], 0.0)
    r['AP'] = r['AF'] + r['AL'] + r['AM'] + r['AN'] + r['AO']
    r['AQ'] = r['AP'] * (1 + rate['door_overhead'] + rate['door_margin']) + rate['delivery']
    r['AR'] = ((r['AF'] + r['AL'] + r['AO']) / (rate['door_divisor'] or 1.0)
               + rate['frame_addon_lm'] * r['X'] + rate['set_addon'])
    cost_plus = rate['method'] == 'cost_plus'
    r['AS'] = r['AQ'] if cost_plus else r['AR']
    r['AT'] = opt['vision'].get(door['vision'], 0.0) * leaves
    r['AU'] = (rate['install_single'] if leaves == 1 else rate['install_double']) if install else 0.0
    r['AV'] = opt['fire'].get(door['fire'], 0.0)
    r['AW'] = rate['hardware'].get(door['hs'], 0.0) if door['hs'] else 0.0
    hw_markup = rate['hw_overhead'] + rate['hw_margin']
    r['AX'] = r['AW'] * (1 + hw_markup) if cost_plus else r['AW'] / (rate['hw_divisor'] or 1.0)
    r['AY'] = 1.0 if cost_plus else rate['uplift']
    r['S'] = (r['AS'] + r['AT'] + r['AU'] + r['AV'] + (door['extras'] or 0.0)) * r['AY']
    r['T'] = r['AX'] * r['AY']
    r['U'] = round_up(r['S'] + r['T'], rate['rounding'])
    r['V'] = r['U'] * qty
    gi_rate = rate['gi'] or 1.0
    r['AZ'] = (r['AD'] + r['AI']) / gi_rate * qty
    r['BA'] = (r['Z'] / 1000.0 * r['X'] * rate['powder_frame'] + r['Y'] * rate['powder_leaf']) * qty
    r['BB'] = (r['Y'] / (rate['honeycomb_area'] or 1.0) if door['infill'] == 'Honeycomb' else 0.0) * qty
    r['BC'] = (r['Y'] if door['infill'] == 'Rockwool' else 0.0) * qty
    r['BD'] = r['Y'] * rate['glue_per_sqm'] * qty
    r['BE'] = (rate['reinf_frame'] + leaves * rate['reinf_leaf']) * qty
    r['BF'] = (1 + leaves) * qty
    r['BG'] = rate['caps_qty'] * qty
    r['BH'] = r['AD'] / gi_rate * qty
    r['BI'] = r['AI'] / gi_rate * qty
    r['BJ'] = (r['AF'] + r['AL']) * qty
    if profile is None:
        check = 'Frame type?'
    elif leaves not in (1, 2):
        check = 'Leaves must be 1 or 2'
    elif not (door['jamb'] and door['frame_thk'] and door['leaf_thk']):
        check = 'Jamb / thickness?'
    elif not r['AA'] and not r['AB']:
        check = 'Jamb too deep for coil'
    elif not r['AH']:
        check = 'Leaf too wide for coil'
    elif not infill:
        check = 'Infill?'
    elif door['hs'] and door['hs'] not in rate['hardware']:
        check = 'HW ref not found'
    elif door['hs'] and not r['AW']:
        check = 'HW cost is 0'
    elif not qty:
        check = 'Qty?'
    else:
        check = 'OK'
    r['W'] = check
    return r
