#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Generate original two-page A4 sample artwork (no third-party assets)."""
from pathlib import Path
import pymupdf as fitz

MM = 72 / 25.4


def label(page, x, y, number, variant):
    width, height = 48 * MM, 32 * MM
    r = fitz.Rect(x, y, x + width, y + height)
    black, white = (0, 0, 0), (1, 1, 1)
    page.draw_rect(r, color=black, fill=black)
    page.draw_circle((x + 10 * MM, y + 9 * MM), 3.5 * MM, color=white, width=1)
    page.draw_line((x + 3 * MM, y + 16 * MM), (r.x1 - 3 * MM, y + 16 * MM), color=white, width=.6)
    page.insert_text((x + 17 * MM, y + 10 * MM), 'STUDIO', fontname='hebo', fontsize=12, color=white)
    page.insert_text((x + 4 * MM, y + 23 * MM), f'PIGMENT / {variant}', fontname='helv', fontsize=10, color=white)
    page.insert_text((x + 4 * MM, y + 28 * MM), f'48 × 32 mm   /   {number:02}', fontname='helv', fontsize=8, color=white)
    for corner, dx, dy in [(r.tl,-1,-1),(r.tr,1,-1),(r.bl,-1,1),(r.br,1,1)]:
        for axis in (0, 1):
            a = fitz.Point(corner)
            b = fitz.Point(corner)
            a[axis] += (dx if axis==0 else dy)*.6*MM
            b[axis] += (dx if axis==0 else dy)*2*MM
            page.draw_line(a,b,color=black,width=.4)


def main():
    path=Path(__file__).parent/'demo-labels.pdf'
    with fitz.open() as doc:
        for i in range(2):
            page=doc.new_page(width=210*MM, height=297*MM)
            page.insert_text((10*MM, 11*MM), 'PIGMENT  /  LABEL SHEET',fontname='hebo',fontsize=13)
            page.insert_text((10*MM, 16*MM), 'Actual-size demo artwork • A4 • individual labels 48 x 32 mm',fontsize=9)
            number=1
            for row in range(6):
                for col in range(3):
                    label(page,(24+col*57)*MM,(23+row*39)*MM,number,'A' if i==0 else 'B')
                    number+=1
            page.draw_rect(fitz.Rect(24*MM,264*MM,49.4*MM,289.4*MM),color=(0,0,0),width=.6)
            page.insert_text((55*MM,278*MM),'1 inch / 25.4 mm',fontsize=10)
            page.insert_text((55*MM,283*MM),'Measure between line centers.',fontsize=8)
        doc.set_metadata({'title':'Pigment demonstration label sheets','author':'Pigment contributors','subject':'Original print calibration example'})
        doc.save(path, garbage=4, deflate=True)
    print(path)


if __name__=='__main__': main()
