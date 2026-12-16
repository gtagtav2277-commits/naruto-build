#!/usr/bin/env python3
"""thai_font.py  เพิ่มอักษรไทยลงไฟล์ฟอนต์ของเกม (Scaleform font.gfx แบบ DefineFont3)

  inject    --gfx font.gfx --ttf Sarabun-Bold.ttf --out font_th.gfx [--scale 1.0] [--left-shift em] [--gap 0.03]
            เอาอักษรไทย (U+0E01-0E3A, 0E3F-0E5B) จากไฟล์ฟอนต์ไทยใส่ลง font.gfx พร้อมรูปที่ขยับแล้ว
            (วรรณยุกต์สูง/ต่ำ/เลื่อนซ้าย, สระล่างเลื่อนลง) ที่รหัส U+F700-F711 ให้ตรงกับ thai_shape.py
            ขนาดตัวอักษรไทยจะปรับให้ความสูงตัว x ตรงกับฟอนต์เดิมอัตโนมัติ (ปรับเพิ่มด้วย --scale)
  preview   --gfx font_th.gfx --text "ข้อความ" --out preview.png [--px 48]    วาดตัวอย่าง (ต้องมี pillow)
  roundtrip --gfx font.gfx                                                    ตรวจว่าอ่านแล้วเขียนกลับได้ไบต์เหมือนเดิม
  info      --gfx font.gfx                                                    สรุปฟอนต์ในไฟล์

ต้องมี fontTools:  pip install fonttools
"""
import argparse, struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import thai_shape as TS

EM = 20480            # DefineFont3: หน่วยฟอนต์ 1 em = 20480
THAI_CODES = list(range(0x0E01, 0x0E3B)) + list(range(0x0E3F, 0x0E5C))


# ---------------------------------------------------------------- bits
class BR:
    def __init__(s, b):
        s.b, s.pos = b, 0

    def ub(s, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((s.b[s.pos >> 3] >> (7 - (s.pos & 7))) & 1)
            s.pos += 1
        return v

    def sb(s, n):
        v = s.ub(n)
        return v - (1 << n) if n and v >> (n - 1) else v


class BW:
    def __init__(s):
        s.bits = []

    def ub(s, n, v):
        for i in range(n - 1, -1, -1):
            s.bits.append((v >> i) & 1)

    def sb(s, n, v):
        s.ub(n, v + (1 << n) if v < 0 else v)

    def tobytes(s):
        bits = s.bits + [0] * ((-len(s.bits)) % 8)
        return bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def nsb(*vs):
    n = 1
    for v in vs:
        n = max(n, (v if v >= 0 else ~v).bit_length() + 1)
    return n


# ---------------------------------------------------------------- shapes
def parse_shape(data):
    """-> contours [[(x,y), [('L',p) | ('Q',c,p)]], ...], fills used"""
    r = BR(data)
    fb, lb = r.ub(4), r.ub(4)
    x = y = 0
    cur = None
    contours, fills = [], set()
    while True:
        if r.ub(1) == 0:
            fl = r.ub(5)
            if fl == 0:
                break
            if fl & 16:
                raise ValueError('new styles in a font glyph')
            if fl & 1:
                n = r.ub(5)
                x, y = r.sb(n), r.sb(n)
                cur = [(x, y), []]
                contours.append(cur)
            if fl & 2:
                fills.add(('f0', r.ub(fb)))
            if fl & 4:
                fills.add(('f1', r.ub(fb)))
            if fl & 8:
                r.ub(lb)
        else:
            if cur is None:
                cur = [(x, y), []]
                contours.append(cur)
            if r.ub(1):
                n = r.ub(4) + 2
                if r.ub(1):
                    dx, dy = r.sb(n), r.sb(n)
                elif r.ub(1):
                    dx, dy = 0, r.sb(n)
                else:
                    dx, dy = r.sb(n), 0
                x, y = x + dx, y + dy
                cur[1].append(('L', (x, y)))
            else:
                n = r.ub(4) + 2
                cx, cy = x + r.sb(n), y + r.sb(n)
                x, y = cx + r.sb(n), cy + r.sb(n)
                cur[1].append(('Q', (cx, cy), (x, y)))
    return contours, fills


def _area(c):
    pts = [c[0]]
    for s in c[1]:
        pts.extend(s[1:])
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
               for i in range(len(pts))) / 2


def encode_shape(contours):
    """เขียน SHAPE ของตัวอักษร (1 fill style) เลือกด้านที่ถมตามทิศของเส้นรอบนอกสุด"""
    big = max(contours, key=lambda c: abs(_area(c)), default=None)
    fill1 = big is not None and _area(big) > 0      # ทิศตามเข็ม (จอ y ลง) -> เนื้ออยู่ด้านขวา -> fill style 1
    w = BW()
    w.ub(4, 1)
    w.ub(4, 0)
    for start, segs in contours:
        w.ub(1, 0)
        w.ub(5, 1 | (4 if fill1 else 2))
        n = nsb(*start)
        w.ub(5, n)
        w.sb(n, start[0])
        w.sb(n, start[1])
        w.ub(1, 1)
        x, y = start
        for sg in segs:
            if sg[0] == 'L':
                dx, dy = sg[1][0] - x, sg[1][1] - y
                n = max(2, nsb(dx, dy))
                w.ub(1, 1)
                w.ub(1, 1)
                w.ub(4, n - 2)
                if dx and dy:
                    w.ub(1, 1)
                    w.sb(n, dx)
                    w.sb(n, dy)
                elif dy:
                    w.ub(1, 0)
                    w.ub(1, 1)
                    w.sb(n, dy)
                else:
                    w.ub(1, 0)
                    w.ub(1, 0)
                    w.sb(n, dx)
                x, y = sg[1]
            else:
                (cx, cy), (ex, ey) = sg[1], sg[2]
                d = (cx - x, cy - y, ex - cx, ey - cy)
                n = max(2, nsb(*d))
                w.ub(1, 1)
                w.ub(1, 0)
                w.ub(4, n - 2)
                for v in d:
                    w.sb(n, v)
                x, y = ex, ey
    w.ub(1, 0)
    w.ub(5, 0)
    return w.tobytes()


# ---------------------------------------------------------------- font3
def swf_tags(b):
    if b[:3] in (b'CFX', b'CWS'):
        raise SystemExit('compressed GFX/SWF is not supported')
    nb = b[8] >> 3
    pos = 8 + (5 + nb * 4 + 7) // 8 + 4
    out = []
    while pos < len(b):
        h = struct.unpack_from('<H', b, pos)[0]
        t, l, hs = h >> 6, h & 63, 2
        if l == 63:
            l, hs = struct.unpack_from('<I', b, pos + 2)[0], 6
        out.append((t, pos, pos + hs, l))
        pos += hs + l
        if t == 0:
            break
    return out


class Font3:
    pass


def load_font(path):
    b = bytearray(Path(path).read_bytes())
    f = Font3()
    f.raw = b
    f.tag = next(((t, hp, bp, l) for t, hp, bp, l in swf_tags(b) if t == 75), None)
    if not f.tag:
        raise SystemExit('no DefineFont3 in this file')
    _, hp, p, blen = f.tag
    f.body = bytes(b[p:p + blen])
    f.id, f.flags, f.lang, nl = struct.unpack_from('<HBBB', b, p)
    p += 5
    f.name = bytes(b[p:p + nl])
    p += nl
    ng = struct.unpack_from('<H', b, p)[0]
    p += 2
    if (f.flags & 0x8C) != 0x8C:
        raise SystemExit('unsupported DefineFont3 flags 0x%02x (need layout + wide offsets + wide codes)' % f.flags)
    base = p
    offs = struct.unpack_from('<%dI' % (ng + 1), b, p)
    codetab = base + offs[ng]
    shapes = [bytes(b[base + offs[i]:base + offs[i + 1]]) for i in range(ng)]
    codes = struct.unpack_from('<%dH' % ng, b, codetab)
    r = codetab + 2 * ng
    f.asc, f.desc, f.lead = struct.unpack_from('<hhh', b, r)
    r += 6
    adv = struct.unpack_from('<%dh' % ng, b, r)
    r += 2 * ng
    bounds = []
    for _ in range(ng):
        n = (5 + 4 * (b[r] >> 3) + 7) // 8
        bounds.append(bytes(b[r:r + n]))
        r += n
    kc = struct.unpack_from('<H', b, r)[0]
    f.kern = bytes(b[r:r + 2 + 6 * kc])
    r += 2 + 6 * kc
    f.glyphs = [dict(code=codes[i], shape=shapes[i], adv=adv[i], bounds=bounds[i]) for i in range(ng)]
    f.body_end_check = (r == f.tag[2] + blen)
    return f


def build_body(f):
    ng = len(f.glyphs)
    head = struct.pack('<HBBB', f.id, f.flags, f.lang, len(f.name)) + f.name + struct.pack('<H', ng)
    offs, pos = [], 4 * (ng + 1)
    for g in f.glyphs:
        offs.append(pos)
        pos += len(g['shape'])
    offs.append(pos)
    out = bytearray(head)
    out += struct.pack('<%dI' % (ng + 1), *offs)
    for g in f.glyphs:
        out += g['shape']
    out += struct.pack('<%dH' % ng, *[g['code'] for g in f.glyphs])
    out += struct.pack('<hhh', f.asc, f.desc, f.lead)
    out += struct.pack('<%dh' % ng, *[g['adv'] for g in f.glyphs])
    for g in f.glyphs:
        out += g['bounds']
    out += f.kern
    return bytes(out)


def build_file(f):
    t, hp, bp, l = f.tag
    body = build_body(f)
    hdr = struct.pack('<HI', (75 << 6) | 63, len(body))
    out = bytearray(f.raw[:hp]) + hdr + body + f.raw[bp + l:]
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)


# ---------------------------------------------------------------- TTF / OTF
class TT:
    def __init__(s, path):
        from fontTools.ttLib import TTFont
        s.f = TTFont(path, fontNumber=0)
        s.cm = s.f.getBestCmap()
        s.gs = s.f.getGlyphSet()
        s.upem = s.f['head'].unitsPerEm
        s.hm = s.f['hmtx']
        s.cache = {}

    def outline(s, code):
        """-> (contours ในหน่วยฟอนต์ [[start, [segs]]], advance) หรือ None"""
        if code in s.cache:
            return s.cache[code]
        from fontTools.pens.recordingPen import DecomposingRecordingPen
        from fontTools.pens.cu2quPen import Cu2QuPen
        from fontTools.pens.basePen import decomposeQuadraticSegment
        name = s.cm.get(code)
        if name is None:
            return None
        rec = DecomposingRecordingPen(s.gs)
        s.gs[name].draw(Cu2QuPen(rec, max_err=s.upem / 1000.0))
        contours, cur = [], None
        for op, args in rec.value:
            if op == 'moveTo':
                cur = [args[0], []]
            elif op == 'lineTo':
                cur[1].append(('L', args[0]))
            elif op == 'qCurveTo':
                if args[-1] is None:
                    raise SystemExit('all-off-curve contour in glyph %s is not supported' % name)
                for c, e in decomposeQuadraticSegment(args):
                    cur[1].append(('Q', c, e))
            elif op in ('closePath', 'endPath'):
                if cur is not None:
                    last = cur[1][-1][-1] if cur[1] else cur[0]
                    if last != cur[0]:
                        cur[1].append(('L', cur[0]))
                    contours.append(cur)
                cur = None
            elif op == 'curveTo':
                raise SystemExit('unexpected cubic curve in glyph %s' % name)
        res = (contours, s.hm[name][0])
        s.cache[code] = res
        return res

    def bounds(s, code):
        o = s.outline(code)
        if not o or not o[0]:
            return None
        ys = [p[1] for c in o[0] for p in [c[0]] + [q for sg in c[1] for q in sg[1:]]]
        xs = [p[0] for c in o[0] for p in [c[0]] + [q for sg in c[1] for q in sg[1:]]]
        return min(xs), min(ys), max(xs), max(ys)


def to_swf(contours, S, tx=0.0, ty=0.0):
    """หน่วยฟอนต์ -> หน่วย DefineFont3 (กลับแกน y), ตัดเส้นยาว 0 ทิ้ง"""
    def T(p):
        return (round((p[0] + tx) * S), -round((p[1] + ty) * S))
    out = []
    for start, segs in contours:
        st = T(start)
        cur, ns = st, []
        for sg in segs:
            e = T(sg[-1])
            if sg[0] == 'L':
                if e != cur:
                    ns.append(('L', e))
            else:
                c = T(sg[1])
                if e == cur and c == cur:
                    continue
                ns.append(('Q', c, e))
            cur = e
        if ns:
            out.append([st, ns])
    return out


def eng_xheight(f):
    for g in f.glyphs:
        if g['code'] == 0x78:
            cs, _ = parse_shape(g['shape'])
            ys = [p[1] for c in cs for p in [c[0]] + [q for sg in c[1] for q in sg[1:]]]
            return -min(ys)
    return None


def thai_glyphs(tt, left_shift, gap):
    """-> {รหัส: (contours หน่วยฟอนต์ที่เลื่อนแล้ว, tx, ty, advance หน่วยฟอนต์)}"""
    up = tt.upem
    res = {}
    adv_fix = {}
    for c in THAI_CODES:
        o = tt.outline(c)
        if not o:
            continue
        contours, adv = o
        tx = 0
        if adv != 0 and (0x0E31 == c or 0x0E34 <= c <= 0x0E3A or 0x0E47 <= c <= 0x0E4E):
            tx, adv = -adv, 0                           # วรรณยุกต์/สระที่ไม่ควรกินที่ แต่ฟอนต์ใส่ advance: ย้ายไปทางซ้ายแทน
            adv_fix[c] = 1
        res[c] = (contours, tx, 0, adv)
    missing = [hex(c) for c in THAI_CODES if c not in res]
    # ---- ตำแหน่งของวรรณยุกต์/สระ (หน่วยฟอนต์) จัดทีละตัวให้ "ขอบล่าง" ของวรรณยุกต์อยู่ระดับเดียวกัน
    vb = [tt.bounds(c) for c in (0x0E31, 0x0E34, 0x0E35, 0x0E36, 0x0E37)]
    vb = [b for b in vb if b]
    if not vb or not tt.bounds(0x0E48):
        raise SystemExit('the font has no Thai upper vowels / tone marks')
    cons_b = [tt.bounds(c) for c in range(0x0E01, 0x0E2F) if tt.bounds(c)]
    cons_top = sorted(b[3] for b in cons_b)[len(cons_b) // 2]
    v_bottom = sorted(b[1] for b in vb)[len(vb) // 2]
    v_top = max(b[3] for b in vb)
    low_target = max(v_bottom, cons_top + gap * up)
    high_target = max(v_top + gap * up, low_target)
    # ---- เลื่อนซ้ายสำหรับพยัญชนะหัวสูง: วรรณยุกต์ต้องอยู่ซ้ายของหัวสูง (คำนวณจากรูปจริง)
    xmax_t = max(tt.bounds(tc)[2] + res[tc][1] for tc in TS.TONES if tc in res)
    need = []
    for c in TS.TALL:
        o = tt.outline(c)
        if not o:
            continue
        pts = [q for cc in o[0] for q in [cc[0]] + [r for sg in cc[1] for r in sg[1:]]]
        above = [q[0] for q in pts if q[1] > cons_top + 0.02 * up]
        if above:
            need.append((min(above) - 0.02 * up) - (o[1] + xmax_t))
    left_dx = -left_shift * up if left_shift is not None else max(min(min(need, default=0), 0), -0.35 * up)
    lv = [tt.bounds(c) for c in TS.LOWV]
    lv_top = max(b[3] for b in lv if b)
    deep = min((tt.bounds(c)[1] for c in TS.DESC if tt.bounds(c)), default=-0.2 * up)
    lowv_dy = (deep - gap * up) - lv_top
    low_dy = high_dy = 0
    for i, tc in enumerate(TS.TONES):
        if tc not in res:
            continue
        contours, tx, _, adv = res[tc]
        ymin = tt.bounds(tc)[1]
        low_dy, high_dy = low_target - ymin, high_target - ymin
        res[TS.PUA_TONE_LOW + i] = (contours, tx, low_dy, 0)
        res[TS.PUA_TONE_HIGH + i] = (contours, tx, high_dy, 0)
        res[TS.PUA_TONE_LEFT + i] = (contours, tx + left_dx, low_dy, 0)
    for i, vc in enumerate(TS.LOWV):
        if vc in res:
            contours, tx, _, adv = res[vc]
            res[TS.PUA_LOWV + i] = (contours, tx, lowv_dy, 0)
    # ---- ตรวจชุดพยัญชนะหัวสูง/หางยาวเทียบกับที่ thai_shape ใช้
    cons = [(c, tt.bounds(c)) for c in range(0x0E01, 0x0E2F) if tt.bounds(c)]
    ym = sorted(b[3] for _, b in cons)[len(cons) // 2]
    tall = {c for c, b in cons if b[3] > 1.2 * ym}
    desc = {c for c, b in cons if b[1] < -0.12 * up}
    info = dict(missing=missing, low_dy=low_dy, high_dy=high_dy, left_dx=left_dx, lowv_dy=lowv_dy,
                tall=tall, desc=desc, moved_marks=sorted(adv_fix))
    return res, info


def cmd_inject(a):
    f = load_font(a.gfx)
    tt = TT(a.ttf)
    S0 = EM / tt.upem
    xh_eng = eng_xheight(f)
    xb = tt.bounds(0x78)
    auto = (xh_eng / (xb[3] * S0)) if (xh_eng and xb) else 1.0
    S = S0 * auto * a.scale
    res, info = thai_glyphs(tt, a.left_shift, a.gap)
    have = {g['code'] for g in f.glyphs}
    added = 0
    for code, (contours, tx, ty, adv) in sorted(res.items()):
        if code in have and not a.force:
            continue
        sh = encode_shape(to_swf(contours, S, tx, ty))
        g = dict(code=code, shape=sh, adv=round(adv * S), bounds=bytes.fromhex('0800'))
        if code in have:
            f.glyphs = [x for x in f.glyphs if x['code'] != code]
        f.glyphs.append(g)
        added += 1
    f.glyphs.sort(key=lambda g: g['code'])
    Path(a.out).write_bytes(build_file(f))
    print(f'font: {f.name.decode("latin1")}  (+{added} glyphs, total {len(f.glyphs)})')
    print(f'Thai size: x-height of the Thai font set to match the game font x-height (auto x{auto:.2f}, --scale {a.scale}) -> x{auto * a.scale:.2f}')
    print('mark shifts (font units, last tone mark): low %+.0f, high %+.0f, left %+.0f; lower vowel %+.0f' % (
        info['low_dy'], info['high_dy'], info['left_dx'], info['lowv_dy']))
    if info['missing']:
        print('WARNING: Thai code points missing in the TTF:', ' '.join(info['missing']))
    if info['tall'] != TS.TALL:
        print('NOTE: tall consonants in this font:', ' '.join(f'U+{c:04X}' for c in sorted(info['tall'])), '| thai_shape.py uses', ' '.join(f'U+{c:04X}' for c in sorted(TS.TALL)))
    if info['desc'] != TS.DESC:
        print('NOTE: consonants with descenders in this font:', ' '.join(f'U+{c:04X}' for c in sorted(info['desc'])), '| thai_shape.py uses', ' '.join(f'U+{c:04X}' for c in sorted(TS.DESC)))
    print('wrote', a.out)


def cmd_roundtrip(a):
    f = load_font(a.gfx)
    same_body = build_body(f) == f.body
    same_file = build_file(f) == bytes(f.raw) or None
    print('glyphs', len(f.glyphs), '| body identical:', same_body, '| whole file identical:', same_file)
    bad = 0
    for g in f.glyphs:
        cs, _ = parse_shape(g['shape'])
        if cs and parse_shape(encode_shape(cs))[0] != cs:
            bad += 1
    print('glyph outlines that survive parse -> encode -> parse unchanged:', len(f.glyphs) - bad, '/', len(f.glyphs))


def cmd_info(a):
    f = load_font(a.gfx)
    cs = sorted(g['code'] for g in f.glyphs)
    print('name', f.name, 'glyphs', len(cs), 'ascent/descent/leading', f.asc, f.desc, f.lead)
    print('thai glyphs:', sum(1 for c in cs if 0x0E00 <= c <= 0x0E7F), '| variants U+F7xx:', sum(1 for c in cs if 0xF700 <= c <= 0xF7FF))
    print('x-height (font units):', eng_xheight(f))


def cmd_preview(a):
    from PIL import Image, ImageDraw, ImageChops
    f = load_font(a.gfx)
    by = {g['code']: g for g in f.glyphs}
    text = TS.shape(a.text) if not a.raw else a.text
    k = 3
    px = a.px * k
    lines = text.split('\\n')
    W = int(max(sum(by[ord(ch)]['adv'] for ch in ln if ord(ch) in by) for ln in lines) * px / EM) + 2 * px
    lh = int((f.asc + f.desc + f.lead) * px / EM)
    H = lh * len(lines) + px
    img = Image.new('L', (W, H), 30)
    for li, ln in enumerate(lines):
        pen = px // 2
        by_y = px // 4 + int(f.asc * px / EM) + li * lh
        for ch in ln:
            g = by.get(ord(ch))
            if not g:
                pen += px // 3
                continue
            cs, _ = parse_shape(g['shape'])
            mask = Image.new('1', (W, H), 0)
            for st, segs in cs:
                pts, cur = [st], st
                for sg in segs:
                    if sg[0] == 'L':
                        pts.append(sg[1])
                    else:
                        for t in range(1, 9):
                            u = t / 8
                            pts.append(((1 - u) ** 2 * cur[0] + 2 * (1 - u) * u * sg[1][0] + u * u * sg[2][0],
                                        (1 - u) ** 2 * cur[1] + 2 * (1 - u) * u * sg[1][1] + u * u * sg[2][1]))
                    cur = sg[-1]
                m = Image.new('1', (W, H), 0)
                ImageDraw.Draw(m).polygon([(pen + x * px / EM, by_y + y * px / EM) for x, y in pts], fill=1)
                mask = ImageChops.logical_xor(mask, m)
            img.paste(235, mask=mask.convert('L'))
            pen += g['adv'] * px / EM
    img.resize((W // k, H // k), Image.LANCZOS).save(a.out)
    print('wrote', a.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('inject')
    p.add_argument('--gfx', required=True)
    p.add_argument('--ttf', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--scale', type=float, default=1.0)
    p.add_argument('--left-shift', type=float, default=None, help='em ที่วรรณยุกต์เลื่อนซ้ายบน ป ฝ ฟ ฬ (ไม่ใส่ = คำนวณจากรูปตัวอักษร)')
    p.add_argument('--gap', type=float, default=0.03, help='em ช่องว่างระหว่างวรรณยุกต์กับสระบน')
    p.add_argument('--force', action='store_true')
    p.set_defaults(fn=cmd_inject)
    p = sp.add_parser('roundtrip')
    p.add_argument('--gfx', required=True)
    p.set_defaults(fn=cmd_roundtrip)
    p = sp.add_parser('info')
    p.add_argument('--gfx', required=True)
    p.set_defaults(fn=cmd_info)
    p = sp.add_parser('preview')
    p.add_argument('--gfx', required=True)
    p.add_argument('--text', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--px', type=int, default=48)
    p.add_argument('--raw', action='store_true', help='ไม่ผ่าน thai_shape (ดูของที่ยังไม่ขยับ)')
    p.set_defaults(fn=cmd_preview)
    a = ap.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()
