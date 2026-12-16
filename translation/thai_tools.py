#!/usr/bin/env python3
"""เครื่องมือแปลไทย Naruto Storm 4 (ทำงานคู่กับ msgtool.py)

  prep  eng_text.tsv batches_dir [--rows 120]   ตัดข้อความอังกฤษเป็นชุดสำหรับแปล (คงลำดับเดิม เพื่อให้เห็นว่าใครพูด)
  check eng_text.tsv th_*.tsv ...               ตรวจคำแปล: แท็ก/ตัวแปรต้องครบ, \\n ต้องเท่าเดิม, ห้ามมี TAB
  merge eng_text.tsv out.tsv th_*.tsv ...       รวมคำแปลเข้ากับไฟล์เต็ม (แถวที่ยังไม่แปลคงเป็นอังกฤษ) -> ส่งให้ msgtool import

ไฟล์คำแปล (th_*.tsv) มี 2 คอลัมน์: เลขแถว<TAB>ข้อความไทย  (ขึ้นบรรทัดใหม่ใช้ \\n เหมือนเดิม, บรรทัดขึ้นต้น # คือหมายเหตุ)
ไฟล์คำแปลไม่มีข้อความต้นฉบับของเกม จึง commit ลงรีโปได้ ส่วน eng_text.tsv ให้สร้างตอนบิลด์เองเท่านั้น
"""
import re, sys, collections
from pathlib import Path

TAG = re.compile(r'<[^<>]+>')
VAR = re.compile(r'[$#]\d+')
THAI = re.compile(r'[\u0E00-\u0E7F]')
LEGAL_MAX = 3000          # EULA ฯลฯ ยาวเกินนี้ ไม่แปล (ข้อความกฎหมายคงภาษาอังกฤษ)

def load_eng(p):
    rows = []
    for ln in open(p, encoding='utf-8-sig').read().split('\n'):
        if ln:
            k, crc, t = ln.rstrip('\r').split('\t', 2)
            rows.append((int(k), crc, t))
    return rows

def load_th(paths):
    d = {}
    for p in paths:
        for n, ln in enumerate(open(p, encoding='utf-8-sig').read().split('\n'), 1):
            ln = ln.rstrip('\r')
            if not ln or ln.startswith('#'): continue
            parts = ln.split('\t')
            if len(parts) != 2 or not parts[0].isdigit():
                sys.exit(f'{p}:{n}: ต้องเป็น "เลขแถว<TAB>ข้อความ" (เจอ {len(parts)} คอลัมน์)')
            d[int(parts[0])] = parts[1]
    return d

def translatable(t):
    return bool(t.strip()) and len(t) <= LEGAL_MAX and re.search(r'[A-Za-z]', TAG.sub('', t))

def prep(eng, outdir, per=120):
    rows = [r for r in load_eng(eng) if translatable(r[2])]
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    nb = 0
    for i in range(0, len(rows), per):
        chunk = rows[i:i + per]
        (out / f'en_{chunk[0][0]:05d}.tsv').write_text(''.join(f'{k}\t{t}\n' for k, _, t in chunk), encoding='utf-8')
        nb += 1
    print(f'แถวที่ต้องแปล {len(rows)} แถว -> {nb} ชุด ใน {out}/')

def problems(en, th):
    errs, warns = [], []
    if '\t' in th or '\n' in th: errs.append('มี TAB/ขึ้นบรรทัดจริงในข้อความ')
    if not th.strip(): errs.append('คำแปลว่าง')
    if collections.Counter(TAG.findall(en)) != collections.Counter(TAG.findall(th)):
        errs.append(f'แท็กไม่ตรง: {TAG.findall(en)} vs {TAG.findall(th)}')
    if collections.Counter(VAR.findall(en)) != collections.Counter(VAR.findall(th)):
        errs.append('ตัวแปร $n/#n ไม่ตรง')
    if en.count('\\n') != th.count('\\n'):
        warns.append(f'จำนวน \\n ต่างจากต้นฉบับ ({en.count(chr(92)+"n")} -> {th.count(chr(92)+"n")})')
    if re.search(r'[A-Za-z]', TAG.sub('', en)) and not THAI.search(th) and th.strip() != en.strip():
        warns.append('ไม่มีอักษรไทยเลย')
    if len(th) > 1.8 * len(en) + 10: warns.append(f'ยาวกว่าต้นฉบับมาก ({len(en)} -> {len(th)}) กล่องข้อความอาจล้น')
    return errs, warns

def check(eng, files):
    en = {k: t for k, _, t in load_eng(eng)}
    th = load_th(files)
    ne = nw = 0
    for k, t in sorted(th.items()):
        if k not in en: print(f'[ERR ] {k}: ไม่มีแถวนี้ในต้นฉบับ'); ne += 1; continue
        e, w = problems(en[k], t)
        for m in e: print(f'[ERR ] {k}: {m}\n        EN: {en[k]}\n        TH: {t}'); ne += 1
        for m in w: print(f'[warn] {k}: {m}'); nw += 1
    print(f'ตรวจ {len(th)} แถว: ผิดพลาด {ne}, เตือน {nw}')
    return ne

def merge(eng, out, files):
    rows, th = load_eng(eng), load_th(files)
    if check(eng, files): sys.exit('มีข้อผิดพลาด ไม่รวมไฟล์ (แก้ตามรายงานด้านบนก่อน)')
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        for k, crc, t in rows:
            f.write(f'{k}\t{crc}\t{th.get(k, t)}\n')
    todo = sum(1 for _, _, t in rows if translatable(t))
    print(f'รวมแล้ว: แปล {len(th)}/{todo} แถวที่ต้องแปล ({100*len(th)/todo:.1f}%) -> {out}')

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('prep', 'check', 'merge'): sys.exit(__doc__)
    if a[0] == 'prep': prep(a[1], a[2], int(a[a.index('--rows') + 1]) if '--rows' in a else 120)
    elif a[0] == 'check': sys.exit(1 if check(a[1], a[2:]) else 0)
    else: merge(a[1], a[2], a[3:])
