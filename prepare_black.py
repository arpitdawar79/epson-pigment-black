#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Flatten a PDF to validated 1-bit grayscale page images for document printing."""
import argparse
import io
import json
from pathlib import Path
import pymupdf as fitz
from PIL import Image

def page_numbers(spec, count):
    if spec is None:
        return list(range(count))
    result = []
    for part in spec.split(','):
        ends = [int(x) for x in part.split('-')]
        if len(ends) > 2 or not ends or not 1 <= ends[0] <= ends[-1] <= count:
            raise ValueError('Page range outside PDF or reversed')
        for n in range(ends[0], ends[-1] + 1):
            if n - 1 not in result:
                result.append(n - 1)
    return result

def mono_page(page, dpi, mode, threshold):
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    gray = Image.frombytes('L', (pix.width, pix.height), pix.samples)
    if mode == 'threshold':
        return gray.point(lambda v: 255 if v >= threshold else 0, mode='1')
    return gray.convert('1', dither=Image.Dither.FLOYDSTEINBERG)

def validate_pdf(path):
    with fitz.open(path) as doc:
        sizes = []
        for page in doc:
            images = page.get_images(full=True)
            if len(images) != 1:
                raise ValueError('Expected exactly one flattened image per page')
            xref, _, width, height, bpc, cs, *_ = images[0]
            if bpc != 1 or cs != 'DeviceGray':
                raise ValueError(f'Unexpected image format: {bpc} bits, {cs}')
            if page.get_text().strip() or page.get_drawings():
                raise ValueError('Unexpected additional page content')
            if fitz.Pixmap(doc, xref).n != 1:
                raise ValueError('Image has extra color channels')
            sizes.append([width, height])
        return sizes

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('pdf', help='PDF path')
    p.add_argument('--output', default='output/pdf/bilevel.pdf')
    p.add_argument('--pages')
    p.add_argument('--dpi', type=int, default=600, choices=[360, 600, 720])
    p.add_argument('--mode', choices=['dither', 'threshold'], default='dither')
    p.add_argument('--threshold', type=int, default=160)
    args = p.parse_args()
    if not 1 <= args.threshold <= 255:
        p.error('Threshold must be 1..255')
    src = Path(args.pdf).expanduser().resolve()
    dst = Path(args.output).expanduser().resolve()
    if dst == src or dst.exists():
        p.error('Choose a new output path; existing files are never overwritten')
    dst.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(src) as doc, fitz.open() as out:
        if doc.needs_pass:
            p.error('Encrypted PDF requires an unlocked copy')
        numbers = page_numbers(args.pages, len(doc))
        for number in numbers:
            page = doc[number]
            mono = mono_page(page, args.dpi, args.mode, args.threshold)
            buf = io.BytesIO()
            mono.save(buf, format='PNG', optimize=True)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            image_xref = new.insert_image(new.rect, stream=buf.getvalue())
            # MuPDF may attach a grayscale ICC profile to PNGs. Endpoints are
            # black/white, so declare DeviceGray explicitly for this 1-bit image.
            out.xref_set_key(image_xref, 'ColorSpace', '/DeviceGray')
            print(f'Prepared original page {number + 1}', flush=True)
        temporary = dst.with_suffix('.partial.pdf')
        out.save(temporary, garbage=4, deflate=True)
    sizes = validate_pdf(temporary)
    temporary.replace(dst)
    report = {'source': str(src), 'output': str(dst), 'original_pages': [n+1 for n in numbers],
              'dpi': args.dpi, 'mode': args.mode, 'image_sizes': sizes,
              'verified': 'Every page contains one 1-bit DeviceGray image only',
              'ink_guarantee': False, 'printed': False,
              'tradeoff': 'Rasterized: removes searchable text, vectors, color, and continuous gray tones.'}
    dst.with_suffix('.json').write_text(json.dumps(report, indent=2))
    print(report['verified'])
    print(dst)

if __name__ == '__main__':
    main()
