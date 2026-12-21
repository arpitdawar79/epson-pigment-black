# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF box selection and physical layout, in PDF points (72 points/inch)."""
import re
import pymupdf as fitz

MM = 72 / 25.4

def selected_box(doc, page, name):
    if name == 'crop':
        return fitz.Rect(page.rect)
    key = {'media': 'MediaBox', 'trim': 'TrimBox', 'bleed': 'BleedBox'}[name]
    kind, value = doc.xref_get_key(page.xref, key)
    if kind == 'array':
        numbers = re.findall(r'[-+]?(?:\d*\.\d+|\d+)', value)
        if len(numbers) != 4:
            raise ValueError(f'Invalid {key}')
        box = fitz.Rect([float(n) for n in numbers]) * page.transformation_matrix * page.rotation_matrix
    elif name == 'media':
        box = page.mediabox * page.transformation_matrix * page.rotation_matrix
    else:
        # PDF defaults for missing TrimBox/BleedBox are CropBox.
        box = fitz.Rect(page.rect)
    if box.is_empty or box.is_infinite or not (page.rect + (-.001,-.001,.001,.001)).contains(box):
        raise ValueError(f'{key} extends beyond visible CropBox; choose box=crop or export a PDF with visible bleed')
    return box

def transformed_size(width, height, rotate):
    return (height, width) if rotate in (90, 270) else (width, height)

def place(width, height, geometry, position='top-left', offset_x=0, offset_y=0,
          scale_x=1, scale_y=1, fit=False, marks=False):
    left, top = geometry['left'], geometry['top']
    gw, gh = geometry['width'], geometry['height']
    pad = 9 * MM if marks else 0
    factor = min((gw-2*pad)/(width*scale_x), (gh-2*pad)/(height*scale_y)) if fit else 1
    if factor <= 0:
        raise ValueError('No printable area available')
    sx, sy = scale_x*factor, scale_y*factor
    ow, oh = width*sx, height*sy
    if position == 'center':
        x, y = left+(gw-ow)/2, top+(gh-oh)/2
    elif position == 'sheet-origin':
        x, y = 0, 0
    else:
        x, y = left+pad, top+pad
    x += offset_x * MM
    y += offset_y * MM
    epsilon = .001  # Floating-point tolerance only, not a printing margin.
    if x-pad < left-epsilon or y-pad < top-epsilon or x+ow+pad > left+gw+epsilon or y+oh+pad > top+gh+epsilon:
        raise ValueError(f'100% artwork/marks do not fit the printable area at this position. '
                         f'Artwork {ow/MM:.3f} x {oh/MM:.3f} mm; printable {gw/MM:.3f} x {gh/MM:.3f} mm. '
                         'Use larger paper or different offsets. No resizing or clipping was performed.')
    return {'x': x, 'y': y, 'width': ow, 'height': oh, 'scale_x': sx, 'scale_y': sy,
            'fit_factor': factor, 'marks_pad': pad}

def point_on_sheet(point, box, rotation, layout):
    x, y = point[0]-box.x0, point[1]-box.y0
    if rotation == 90: x, y = box.height-y, x
    elif rotation == 180: x, y = box.width-x, box.height-y
    elif rotation == 270: x, y = y, box.width-x
    return [layout['x']+x*layout['scale_x'], layout['y']+y*layout['scale_y']]
