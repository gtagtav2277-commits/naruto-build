#!/usr/bin/env python3
"""เพิ่ม/แทนไฟล์ใน CPK (CRI) โดยคงไฟล์เดิมไว้ทุกไบต์: ใช้สร้าง launch.cpk ตัวแทนที่มี messageInfo ภาษาไทย
  python cpk_build.py ORIG.cpk OUT.cpk "data/message/SWITCH/eng/messageInfo.bin.xfbin" new_file
ไฟล์ใหม่เก็บแบบไม่บีบอัด (FileSize == ExtractSize) ต่อท้ายส่วนข้อมูล แล้วเขียนตาราง TOC + header ใหม่"""
import struct, sys

TS = {0: ('B', 1), 1: ('b', 1), 2: ('H', 2), 3: ('h', 2), 4: ('I', 4), 5: ('i', 4), 6: ('Q', 8), 7: ('q', 8), 8: ('f', 4), 9: ('d', 8)}
ALIGN = 0x800

def _rd(d, p, ty, S):
    if ty in TS:
        f, n = TS[ty]; return struct.unpack_from('>' + f, d, p)[0], p + n
    if ty == 0xa: return S(struct.unpack_from('>I', d, p)[0]), p + 4
    if ty == 0xb:
        o, n = struct.unpack_from('>II', d, p); return ('data', o, n), p + 8
    raise ValueError('unknown column type %d' % ty)

def utf_parse(d, o):
    assert d[o:o + 4] == b'@UTF', 'ไม่ใช่ตาราง @UTF (อาจถูก mask)'
    size, = struct.unpack_from('>I', d, o + 4); b = o + 8
    ver, ro, so, do, name, ncol, rw, nrow = struct.unpack_from('>HHIIIHHI', d, b)
    strs = d[b + so:b + do]
    S = lambda x: strs[x:strs.index(b'\0', x)].decode('utf-8')
    p, cols = b + 0x18, []
    for _ in range(ncol):
        f = d[p]; p += 1
        nm = S(struct.unpack_from('>I', d, p)[0]); p += 4
        st, ty = f >> 4, f & 15; const = None
        if st == 3: const, p = _rd(d, p, ty, S)
        cols.append((nm, st, ty, const))
    rows, q = [], b + ro
    for _ in range(nrow):
        row = {}
        for nm, st, ty, const in cols:
            if st == 5: row[nm], q = _rd(d, q, ty, S)
            elif st == 3: row[nm] = const
            else: row[nm] = None
        rows.append(row)
    return dict(name=S(name), ver=ver, cols=cols, rows=rows, total=size + 8)

def utf_build(t):
    """ตารางจาก utf_parse (ค่าใน rows แก้ได้) -> ไบต์ @UTF ; คอลัมน์ data (ชนิด 0xb) รองรับเฉพาะขนาด 0"""
    strings = bytearray(); pos = {}
    def string(s):
        if s not in pos:
            pos[s] = len(strings); strings.extend(s.encode('utf-8') + b'\0')
        return pos[s]
    string('<NULL>')
    name_at = string(t['name'])
    colb = bytearray(); rowb = bytearray()
    for nm, st, ty, const in t['cols']:
        colb += bytes([(st << 4) | ty]) + struct.pack('>I', string(nm))
        if st == 3: colb += _enc(ty, const, string)
    for r in t['rows']:
        for nm, st, ty, const in t['cols']:
            if st == 5: rowb += _enc(ty, r[nm], string)
    width = sum(_size(ty) for nm, st, ty, c in t['cols'] if st == 5)
    ro = 0x18 + len(colb)
    so = ro + len(rowb)
    body = bytearray(struct.pack('>HHIIIHHI', t['ver'], ro, so, so + len(strings), name_at, len(t['cols']), width, len(t['rows'])))
    body += colb + rowb + strings
    body += bytes(-len(body) % 8)
    # data_off (offset 8 in the header) = end of the string pool, padded
    struct.pack_into('>I', body, 8, len(body))
    return b'@UTF' + struct.pack('>I', len(body)) + bytes(body)

def _size(ty): return TS[ty][1] if ty in TS else 4 if ty == 0xa else 8
def _enc(ty, v, string):
    if ty in TS: return struct.pack('>' + TS[ty][0], v)
    if ty == 0xa: return struct.pack('>I', string(v))
    assert v == ('data', 0, 0), 'data column not empty'
    return struct.pack('>II', 0, 0)

def chunk(magic, table):
    return magic + b'\xff\0\0\0' + struct.pack('<I', len(table)) + bytes(4) + table

def build(orig, name, blob):
    hdr = utf_parse(orig, 0x10)
    h = hdr['rows'][0]
    toc_at = h['TocOffset']
    assert orig[toc_at:toc_at + 4] == b'TOC '
    toc = utf_parse(orig, toc_at + 0x10)
    content = h['ContentOffset']
    base = min(content, toc_at, 0x800)
    # 1. a re-encoded table must read back equal, and the header one must fit its old place
    for t in (hdr, toc):
        assert utf_parse(utf_build(t), 0) ['rows'] == t['rows'], 'round trip failed'
    dirn, _, fn = name.rpartition('/')
    new_off = (len(orig) + ALIGN - 1) // ALIGN * ALIGN
    rows = [r for r in toc['rows'] if not (r['DirName'] == dirn and r['FileName'] == fn)]
    rows.append(dict(DirName=dirn, FileName=fn, FileSize=len(blob), ExtractSize=len(blob), FileOffset=new_off - base, ID=0, UserString='<NULL>'))
    rows.sort(key=lambda r: (r['DirName'] + '/' + r['FileName']).lower())   # the TOC is kept sorted by full path
    for i, r in enumerate(rows): r['ID'] = i
    toc['rows'] = rows
    tbl = chunk(b'TOC ', utf_build(toc))
    assert toc_at + len(tbl) <= content, 'ตาราง TOC ใหม่ใหญ่เกินที่เดิม'
    out = bytearray(orig)
    out[toc_at:content] = tbl.ljust(content - toc_at, b'\0')
    out += bytes(new_off - len(out)) + blob
    out += bytes(-len(out) % ALIGN)
    delta = len(out) - len(orig)
    h['TocSize'] = len(tbl)
    h['ContentSize'] += delta
    h['EnabledPackedSize'] += len(blob); h['EnabledDataSize'] += len(blob)
    h['Files'] = len(rows)
    ht = chunk(b'CPK ', utf_build(hdr))
    old_len = 0x10 + hdr['total']
    assert len(ht) == old_len, 'header ใหม่ขนาดไม่เท่าเดิม (%d vs %d)' % (len(ht), old_len)
    out[0:len(ht)] = ht
    return bytes(out)

if __name__ == '__main__':
    if len(sys.argv) != 5: sys.exit(__doc__)
    orig, outp, name, newf = sys.argv[1:]
    res = build(open(orig, 'rb').read(), name, open(newf, 'rb').read())
    open(outp, 'wb').write(res)
    print('wrote', outp, len(res), 'bytes')
