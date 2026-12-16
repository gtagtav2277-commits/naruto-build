#!/usr/bin/env python3
"""thai_shape.py  ปรับข้อความไทยให้แสดงถูกในฟอนต์ Scaleform (ไม่มี OpenType shaping)

เกม/ฟอนต์วาดตัวอักษรทีละตัว ไม่ขยับวรรณยุกต์และสระล่างให้เอง สคริปต์นี้จึงเปลี่ยนตัวอักษรที่ต้องขยับ
ให้เป็น "รหัสพิเศษ" (Private Use Area) ที่ thai_font.py สร้างรูปที่ขยับแล้วไว้ในฟอนต์

  U+F700-F704  วรรณยุกต์ ่ ้ ๊ ๋ และ ์   ตำแหน่งต่ำ  (บนพยัญชนะที่ไม่มีสระบน)
  U+F705-F709  วรรณยุกต์ ่ ้ ๊ ๋ และ ์   ตำแหน่งสูง  (เหนือสระบน ิ ี ึ ื ั ็ ํ)
  U+F70A-F70E  วรรณยุกต์ ่ ้ ๊ ๋ และ ์   ตำแหน่งต่ำ เลื่อนซ้าย (บน ป ฝ ฟ ที่หัวสูง)
  U+F70F-F711  สระล่าง ุ ู ฺ  เลื่อนลง (ใต้ ฎ ฏ ฐ ญ ที่มีหาง)
  และ "วรรณยุกต์ + ำ" จะแยกเป็น ํ + วรรณยุกต์สูง + า

ใช้:  python thai_shape.py in.tsv out.tsv      (ไฟล์ 2 คอลัมน์ เลขแถว<TAB>ข้อความ; บรรทัดขึ้นต้น # คงเดิม)
ใช้กับไฟล์ที่ได้จาก thai_tools.py merge ก่อนส่งให้ msgtool import
"""
import re, sys

TONES = [0x0E48, 0x0E49, 0x0E4A, 0x0E4B, 0x0E4C]      # ่ ้ ๊ ๋ ์
LOWV = [0x0E38, 0x0E39, 0x0E3A]                        # ุ ู ฺ
UPPER = {0x0E31, 0x0E34, 0x0E35, 0x0E36, 0x0E37, 0x0E47, 0x0E4D}   # ั ิ ี ึ ื ็ ํ
TALL = {0x0E1B, 0x0E1D, 0x0E1F, 0x0E2C}              # ป ฝ ฟ ฬ
DESC = {0x0E0D, 0x0E0E, 0x0E0F, 0x0E10}                # ญ ฎ ฏ ฐ

PUA_TONE_LOW = 0xF700
PUA_TONE_HIGH = 0xF705
PUA_TONE_LEFT = 0xF70A
PUA_LOWV = 0xF70F

_SARA_AM = re.compile('([\u0E48-\u0E4C])\u0E33')


def shape(text, tall=TALL, desc=DESC):
    text = _SARA_AM.sub('\u0E4D\\1\u0E32', text)
    out = []
    base = None
    has_upper = False
    for ch in text:
        c = ord(ch)
        if 0x0E01 <= c <= 0x0E2E:
            base, has_upper = c, False
            out.append(ch)
        elif c in UPPER:
            has_upper = True
            out.append(ch)
        elif c in LOWV:
            out.append(chr(PUA_LOWV + c - LOWV[0]) if base in desc else ch)
        elif c in TONES:
            i = c - TONES[0]
            if has_upper:
                out.append(chr(PUA_TONE_HIGH + i))
            elif base in tall:
                out.append(chr(PUA_TONE_LEFT + i))
            else:
                out.append(chr(PUA_TONE_LOW + i))
        else:
            base, has_upper = None, False
            out.append(ch)
    return ''.join(out)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    n = 0
    with open(src, encoding='utf-8-sig') as f, open(dst, 'w', encoding='utf-8', newline='\n') as g:
        for ln in f.read().split('\n'):
            ln = ln.rstrip('\r')
            if not ln or ln.startswith('#'):
                g.write(ln + '\n')
                continue
            k, sep, t = ln.partition('\t')
            if any(0xF700 <= ord(ch) <= 0xF7FF for ch in t):
                sys.exit(f'แถว {k}: มีรหัส U+F7xx อยู่แล้ว (เคยผ่าน thai_shape มาแล้ว?)')
            s = shape(t)
            n += s != t
            g.write(f'{k}\t{s}\n')
    print(f'shaped {n} rows -> {dst}')


if __name__ == '__main__':
    main()
