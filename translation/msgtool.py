#!/usr/bin/env python3
"""แกะ/ใส่ข้อความใน messageInfo.bin.xfbin (Naruto Storm 4, Switch)
  export: python msgtool.py export messageInfo.bin.xfbin text.tsv
  import: python msgtool.py import messageInfo.bin.xfbin text.tsv new.xfbin
แก้เฉพาะคอลัมน์ text ใน tsv ( \\n = ขึ้นบรรทัดใหม่ )"""
import struct, sys

def parse(d):
    i = d.find(struct.pack('<I', 1001), 0, 4096)
    if i < 12: sys.exit('ไม่พบตารางข้อความ')
    n, = struct.unpack_from('<I', d, i + 4)
    first = i + 8 + struct.unpack_from('<Q', d, i + 8)[0]
    size, = struct.unpack_from('>I', d, i - 4)
    assert struct.unpack_from('>I', d, i - 16)[0] == size + 4, 'header ไม่ตรง'
    rows = []
    for k in range(n):
        e = first + 40 * k
        crc, = struct.unpack_from('<I', d, e)
        off, = struct.unpack_from('<Q', d, e + 16)
        s = e + 16 + off
        rows.append((crc, e, d[s:d.index(b'\0', s)].decode('utf-8')))
    return i, size, rows

esc = lambda s: s.replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t')
def unesc(s):
    out, it = [], iter(s)
    for c in it:
        if c == '\\':
            c = next(it, '\\'); c = {'n': '\n', 'r': '\r', 't': '\t'}.get(c, c)
        out.append(c)
    return ''.join(out)

mode, src = sys.argv[1], open(sys.argv[2], 'rb').read()
i, size, rows = parse(src)
if mode == 'export':
    with open(sys.argv[3], 'w', encoding='utf-8', newline='\n') as f:
        for k, (crc, _, t) in enumerate(rows):
            f.write(f'{k}\t{crc:08x}\t{esc(t)}\n')
    print('export', len(rows), 'ข้อความ')
else:
    new = {}
    for line in open(sys.argv[3], encoding='utf-8-sig').read().split('\n'):
        if line:
            k, crc, t = line.rstrip('\r').split('\t', 2)
            k = int(k)
            assert rows[k][0] == int(crc, 16), f'แถว {k} รหัสไม่ตรง'
            if unesc(t) != rows[k][2]: new[k] = unesc(t)
    end = i + size                      # ท้ายข้อมูลของ chunk
    add = bytearray(); d = bytearray(src)
    for k, t in new.items():
        e = rows[k][1]
        struct.pack_into('<Q', d, e + 16, end + len(add) - (e + 16))
        b = t.encode('utf-8') + b'\0'
        add += b + b'\0' * (-len(b) % 8)
    struct.pack_into('>I', d, i - 4, size + len(add))
    struct.pack_into('>I', d, i - 16, size + len(add) + 4)
    d[end:end] = add
    open(sys.argv[4], 'wb').write(d)
    print('แก้', len(new), 'ข้อความ')
