#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prepare audited pigment-channel print jobs with explicit physical dimensions."""
import argparse
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import print_batch
from datetime import datetime
import json
import math
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import numpy as np
import pymupdf as fitz
from PIL import Image, ImageDraw
from audit_escp2 import audit
from prepare_black import page_numbers
from print_layout import MM, selected_box, transformed_size, place, point_on_sheet
from feeders import FEEDERS, feeder_name
from printer_config import validate_endpoint

ROOT = Path(__file__).resolve().parent
DEFAULT_PDF = os.environ.get('PIGMENT_DEFAULT_PDF', '')
BOOL_KEYS = {'print', 'fit', 'reverse', 'collate', 'calibration', 'test-chart', 'edge-test', 'white-margins', 'preflight-only', 'marks', 'borderless', 'list-feeders'}
ALIASES = {'file': 'file', 'page': 'pages', 'printer': 'host', 'ink': 'max-ink',
           'offset_x': 'offset-x', 'offset_y': 'offset-y', 'output_dir': 'output-dir'}

def normalize(argv):
    result = []
    for arg in argv:
        if not arg.startswith('-') and '=' in arg:
            key, value = arg.split('=', 1)
            key = ALIASES.get(key, key.replace('_', '-'))
            if key in BOOL_KEYS:
                if value.lower() in ('yes','true','1','on'):
                    result.append('--'+key)
                elif value.lower() in ('no','false','0','off'):
                    if key in ('collate','borderless','white-margins'): result.append('--no-'+key)
                else: raise ValueError(f'{key} must be yes or no')
            else:
                result.extend(['--'+key, value])
        else: result.append(arg)
    return result

def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument('pdf', nargs='?', help='PDF path; alternatively file=PATH')
    p.add_argument('--file', help='Input PDF path')
    p.add_argument('--pages', '--page', default='1', help='1-based pages: 1, 1-3,5, or all')
    p.add_argument('--paper', default='auto', help='auto, A4, A3, A3+, Letter, 4x6, 5x7, or WIDTHxHEIGHTmm')
    p.add_argument('--box', choices=['media','trim','bleed','crop'], default='media', help='PDF box; media retains bleed/crop marks')
    p.add_argument('--dpi', type=int, choices=[360,720], default=720)
    p.add_argument('--media', choices=['plain','matte'], default='matte', help='Gutenprint paper profile')
    p.add_argument('--feeder', '--source', dest='source', type=feeder_name, choices=list(FEEDERS), default='auto',
                   help='Real printer Auto Select, numbered cassettes, rear feeder, or rear straight-through slot')
    p.add_argument('--list-feeders', action='store_true', help='Show feeder capabilities without preparing or printing')
    p.add_argument('--direction', choices=['uni','bi'], default='bi', help='bi prints in both directions for speed, uni favors precise alignment')
    p.add_argument('--quality', choices=['standard','smooth','fine'], default='smooth',
                   help='Gutenprint pass scheduling: standard 1x, smooth 2x, fine 4x. Extra passes take longer.')
    p.add_argument('--black-point', type=int, default=0, help='Map near-black grays up to this level to maximum K. Try 25 for solid label backgrounds (0..64).')
    p.add_argument('--white-margins', action=argparse.BooleanOptionalAction, help='Auto per page. Yes requires verified white margins, no disables margin cropping')
    p.add_argument('--edge-test', action='store_true', help='Repeat identical patches at top, middle and bottom of A4')
    p.add_argument('--borderless', action=argparse.BooleanOptionalAction, help='Auto fallback for edge ink. Yes forces borderless, no forbids it. Never expands artwork')
    p.add_argument('--dither', choices=['EvenTone','HybridEvenTone','Ordered','Adaptive','VeryFast'], default='EvenTone', help='Native halftoning algorithm')
    p.add_argument('--position', choices=['top-left','center','sheet-origin'], help='Sheet origin for matching sheets and borderless, printable top-left for smaller pages')
    p.add_argument('--offset-x', type=float, default=0, help='Placement offset in mm; right is positive')
    p.add_argument('--offset-y', type=float, default=0, help='Placement offset in mm; down is positive')
    p.add_argument('--rotate', type=int, choices=[0,90,180,270], default=0, help='Extra clockwise rotation')
    p.add_argument('--scale', type=float, default=100, help='Locked at 100 percent for cutting')
    p.add_argument('--x-correction', type=float, default=100, help='Measured printer calibration, X percent')
    p.add_argument('--y-correction', type=float, default=100, help='Measured printer calibration, Y percent')
    p.add_argument('--fit', action='store_true', help='Unsupported for actual-size printing')
    p.add_argument('--marks', action='store_true', help='Add four external cross marks; cutter-specific patterns are not implied')
    p.add_argument('--max-ink', type=float, default=.5, help='Maximum raw K drive, >0 to 1.0; 0.5 is a starting point, calibrate with test-chart')
    p.add_argument('--tone', choices=['continuous','threshold','dither'], default='continuous')
    p.add_argument('--threshold', type=int, default=160)
    p.add_argument('--gamma', type=float, default=1)
    p.add_argument('--contrast', type=float, default=1)
    p.add_argument('--brightness', type=float, default=0, help='Gray-value offset, -100 to 100')
    p.add_argument('--batch', choices=['auto','separate'], default='auto',
                   help='Share one printer setup across compatible sheets, or reset on each sheet')
    p.add_argument('--copies', type=int, default=1)
    p.add_argument('--collate', action=argparse.BooleanOptionalAction, default=True)
    p.add_argument('--reverse', action='store_true')
    p.add_argument('--subset', choices=['all','odd','even'], default='all')
    p.add_argument('--calibration', action='store_true', help='100 mm rulers and one-inch square instead of PDF artwork')
    p.add_argument('--test-chart', action='store_true', help='Small K-only density chart instead of PDF artwork')
    p.add_argument('--preflight-only', action='store_true', help='Check geometry and margins without writing printer files or printing')
    p.add_argument('--output-dir', help='New job directory; default is unique under output/jobs')
    p.add_argument('--output', help='Single-page ESC/P2 path; compatibility with previous utility')
    p.add_argument('--host', default=os.environ.get('PIGMENT_PRINTER_HOST', ''), help='Printer hostname/IP; required to send')
    p.add_argument('--port', type=int, default=9100)
    p.add_argument('--print', dest='submit', action='store_true', help='Actually transmit all prepared pages/copies')
    p.add_argument('--send-to', help='Compatibility alias: hostname and explicit request to transmit')
    return p

def resolve_feeder(requested):
    return feeder_name(requested)

PASS_MULTIPLIER = {'standard':1, 'smooth':2, 'fine':4}

def native_options(args, paper):
    options = ['--dpi',str(args.dpi),'--source',FEEDERS[resolve_feeder(args.source)][0],
               '--direction','Unidirectional' if args.direction == 'uni' else 'Bidirectional',
               '--dither',args.dither,'--pass-multiplier',str(PASS_MULTIPLIER[args.quality]),
               '--media',args.media.capitalize()]
    if args.borderless: options.append('--borderless')
    names = {'a4':'A4','a3':'A3','a3+':'A3plus','a3plus':'A3plus','letter':'Letter'}
    if paper.lower() in names:
        return options+['--paper',names[paper.lower()]]
    small = {'4x6':('101.6','152.4'), '5x7':('127','177.8')}
    if paper.lower() in small:
        w,h = small[paper.lower()]
        return options+['--paper','Custom','--width-mm',w,'--height-mm',h]
    import re
    match = re.fullmatch(r'(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm', paper.lower())
    if not match: raise ValueError('paper must be auto, A4, A3, A3+, Letter, 4x6, 5x7, or 230x320mm')
    return options+['--paper','Custom','--width-mm',match[1],'--height-mm',match[2]]

def geometry(args, paper):
    options = native_options(args, paper)
    try:
        result = json.loads(subprocess.check_output([str(ROOT/'pigment_raster'),'--geometry',*options], text=True, stderr=subprocess.PIPE))
    except subprocess.CalledProcessError as exc:
        raise ValueError(exc.stderr.strip() or 'Native geometry check failed') from exc
    return result, options

def check_values(p, a):
    numeric = [a.offset_x,a.offset_y,a.scale,a.x_correction,a.y_correction,a.max_ink,a.gamma,a.contrast,a.brightness]
    if not all(math.isfinite(x) for x in numeric): p.error('Numeric controls must be finite')
    if not (0 < a.max_ink <= 1 and 1 <= a.copies <= 100 and 1 <= a.port <= 65535):
        p.error('Raw K drive must be >0..1.0, copies 1..100, port 1..65535')
    if round(a.max_ink*255) == 0: p.error('Raw K drive is below 8-bit precision; use at least 0.002')
    if not (1 <= a.threshold <= 255 and .1 <= a.gamma <= 10 and 0 <= a.contrast <= 5 and -100 <= a.brightness <= 100):
        p.error('Invalid tone controls; see --help')
    if a.fit or a.scale != 100:
        p.error('Actual-size printing requires scale=100 and fit=no. Use larger paper if necessary.')
    if not (90 <= a.x_correction <= 110 and 90 <= a.y_correction <= 110):
        p.error('Axis calibration must be 90..110%')
    if not 0 <= a.black_point <= 64: p.error('Black point must be between 0 and 64')
    if sum((a.calibration,a.test_chart,a.edge_test)) > 1: p.error('Choose one chart')
    if a.edge_test:
        if (a.x_correction != 100 or a.y_correction != 100 or a.rotate or a.offset_x
                or a.offset_y or a.marks or a.position not in (None,'sheet-origin')):
            p.error('Edge tests require 100% at sheet origin with no adjustments or marks')
    if a.white_margins and (a.borderless or a.calibration or a.test_chart or a.edge_test):
        p.error('white_margins=yes requires a PDF and standard margins. Omit borderless=yes.')
    if a.edge_test and (a.paper.lower() not in ('auto','a4') or a.source in ('rear-slot','cassette1')):
        p.error('Edge test requires A4 with auto, cassette2 or rear')
    if a.preflight_only and (a.submit or a.send_to): p.error('Preflight-only cannot print')
    if a.file and a.pdf: p.error('Provide file=PATH or a positional PDF, not both')
    try:
        validate_endpoint(a.send_to or a.host, a.port, required=bool(a.submit or a.send_to))
    except ValueError as exc:
        p.error(str(exc))

class MarginOverflow(ValueError):
    """Nonwhite pixels fall outside the bordered imageable area."""

def page_args(args, mode):
    return argparse.Namespace(**{**vars(args), 'borderless':mode == 'borderless',
                                 'white_margins':mode == 'white_margins'})

def plan_page(args, doc, dimension, get_geometry):
    n,box,w,h = dimension
    geo,_ = get_geometry(bool(args.borderless))
    # Named paper sizes in Gutenprint are rounded to integer points. Recognize
    # the corresponding PDF without ever scaling it to those rounded dimensions.
    sw,sh = geo['paper_width'],geo['paper_height']
    if abs(w-sw) <= .5: sw = w
    if abs(h-sh) <= .5: sh = h
    matching = (w,h) == (sw,sh)
    sx,sy = args.x_correction/100,args.y_correction/100
    mode = 'borderless' if args.borderless else 'standard'
    position = args.position or ('sheet-origin' if matching or (args.borderless and not args.marks) else 'top-left')
    layout = None
    if not args.borderless and not matching:
        try:
            layout = place(w,h,geo,position,args.offset_x,args.offset_y,sx,sy,marks=args.marks)
            if args.white_margins: mode = 'white_margins'
        except ValueError:
            if n is None and not args.edge_test: raise
            # The PDF may still fit the physical sheet with white outer margins.
    if layout is None:
        sheet = dict(geo,left=0,top=0,width=sw,height=sh)
        if matching and not args.marks:
            # Calibration/registration can shift blank paper outside the sheet.
            # The full-resolution ink bounds below must still fit.
            layout = place(w,h,dict(sheet,width=w*sx,height=h*sy),'sheet-origin',
                           scale_x=sx,scale_y=sy)
            layout['x'] = args.offset_x*MM + ((sw-layout['width'])/2 if position=='center' else 0)
            layout['y'] = args.offset_y*MM + ((sh-layout['height'])/2 if position=='center' else 0)
        else:
            layout = place(w,h,sheet,position,args.offset_x,args.offset_y,sx,sy,marks=args.marks)
        if not args.borderless and not args.edge_test:
            # External marks need the reserved printable padding as well.
            if args.white_margins is False or args.marks:
                if args.borderless is False or args.white_margins:
                    raise ValueError('Page or marks require borderless printing or a larger sheet')
                mode = 'borderless'
            else:
                mode = 'white_margins'
    entry = {'original_page': None if n is None else n+1, 'box':list(box),
             'source_size_mm':[box.width/MM,box.height/MM], 'layout':layout,
             'position':position, 'sheet_size_points':[sw,sh],
             'placement_mm':[layout['x']/MM,layout['y']/MM],
             'printed_size_mm':[layout['width']/MM,layout['height']/MM]}
    if n is not None:
        trim = selected_box(doc,doc[n],'trim')
        entry['trim_corners_on_sheet_mm'] = [[v/MM for v in point_on_sheet(pt,box,args.rotate,layout)]
            for pt in (trim.tl,trim.tr,trim.br,trim.bl)]
    if mode == 'white_margins':
        try:
            prepare_artwork(page_args(args,mode),doc,entry,geo)
        except MarginOverflow:
            if args.white_margins or args.borderless is False: raise
            mode = 'borderless'
            entry['border_reason'] = 'Ink reaches the standard margins'
    geo,_ = get_geometry(mode == 'borderless')
    entry.update(border_mode=mode,geometry_points=geo)
    if mode == 'borderless' and (args.preflight_only or args.offset_x or args.offset_y or sx!=1 or sy!=1):
        prepare_artwork(page_args(args,mode),doc,entry,geo)
    return entry

def plan_job(args, doc):
    chart = args.calibration or args.test_chart or args.edge_test
    numbers = [None] if chart else page_numbers(None if args.pages == 'all' else args.pages, len(doc))
    if not chart:
        numbers = [n for n in numbers if args.subset == 'all' or (n+1)%2 == (1 if args.subset == 'odd' else 0)]
    if args.reverse: numbers.reverse()
    if not numbers: raise ValueError('No pages remain after selection')
    if args.output and len(numbers) != 1: raise ValueError('--output is for one page; use --output-dir for page ranges')
    dimensions = []
    for n in numbers:
        if args.edge_test:
            box = fitz.Rect(0,0,210*MM,297*MM)
        else:
            box = fitz.Rect(0,0,125*MM,125*MM) if n is None else selected_box(doc, doc[n], args.box)
        w,h = transformed_size(box.width, box.height, args.rotate)
        dimensions.append((n,box,w,h))
    papers = (['4x6','5x7'] if args.source == 'cassette1' else ['A4','A3','A3+']) if args.paper.lower() == 'auto' else [args.paper]
    errors = []
    for paper in papers:
        try:
            cache = {}
            def get_geometry(borderless):
                if borderless not in cache:
                    cache[borderless] = geometry(page_args(args,'borderless' if borderless else 'standard'),paper)
                return cache[borderless]
            entries = [plan_page(args,doc,d,get_geometry) for d in dimensions]
            modes = {e['border_mode']=='borderless' for e in entries}
            geo,options = get_geometry(modes.pop()) if len(modes)==1 else (None,None)
            return paper,geo,options,entries
        except ValueError as exc: errors.append(f'{paper}: {exc}')
    raise ValueError('\n'.join(errors))

def ink_lut(max_ink):
    if not math.isfinite(max_ink) or not 0 < max_ink <= 1:
        raise ValueError('Raw K drive must be >0..1.0')
    kmax = round(max_ink*255)
    if kmax == 0: raise ValueError('Raw K drive is below 8-bit precision; use at least 0.002')
    return bytes(round((255-i)*kmax/255) for i in range(256))

def density_levels(max_ink):
    return [max_ink*i/5 for i in range(1,6)]

def edge_test_image(dpi):
    unit = dpi/25.4
    px = lambda mm: round(mm*unit)
    sheet = Image.new('L',(px(210),px(297)),255)
    strip = Image.new('L',(px(182),px(30)),255)
    draw = ImageDraw.Draw(strip)
    for i,gray in enumerate((0,13,25,64)):
        x=px(i*46)
        draw.rectangle((x,0,x+px(43)-1,px(24)-1),fill=gray)
        draw.text((x+px(3),px(17)),'Aa 018  |  matte',fill=255,font_size=px(2.8))
        draw.text((x+px(3),px(25)),f'Gray {gray}',fill=0,font_size=px(2.6))
    for top in (10,133.5,257):
        sheet.paste(strip,(px(14),px(top)))
    return sheet

def special_image(args, dpi):
    if args.edge_test:
        return edge_test_image(dpi)
    side = round(125*MM*dpi/72)
    image = Image.new('L',(side,side),255)
    draw = ImageDraw.Draw(image)
    unit = dpi/25.4
    if args.calibration:
        x,y = round(12*unit),round(12*unit)
        def square(left,top,span):
            right,bottom = left+span,top+span
            draw.line([(left,top),(right,top),(right,bottom),(left,bottom),(left,top)],
                      fill=0,width=round(.2*unit)|1)
        square(x,y,round(100*unit))
        square(round(49*unit),round(49*unit),dpi)
        draw.text((round(49*unit),round(77*unit)),'1 inch / 25.4 mm',fill=0,font_size=round(2.5*unit))
        for mm in range(0,101):
            tick = 3 if mm%10 == 0 else 1.5
            px,py = x+round(mm*unit),y+round(mm*unit)
            draw.line((px,y,px,y+round(tick*unit)),fill=0,width=max(1,round(.15*unit)))
            draw.line((x,py,x+round(tick*unit),py),fill=0,width=max(1,round(.15*unit)))
        draw.text((x,round(117*unit)),'100 mm X / Y: measure line centers',fill=0,font_size=round(2.3*unit))
    else:
        draw.text((round(5*unit),round(5*unit)),'Pigment K: raw drive, not tank level',fill=0,font_size=round(3*unit))
        for i, amount in enumerate(density_levels(args.max_ink)):
            x=round((5+i*23)*unit)
            value=round(255*(1-amount/args.max_ink))
            draw.rectangle((x,round(15*unit),x+round(15*unit),round(30*unit)),fill=value)
            draw.text((x,round(33*unit)),f'{amount:.0%} raw',fill=0,font_size=round(3*unit))
        draw.text((round(5*unit),round(43*unit)),'Choose a dark, sharp patch after drying.',fill=0,font_size=round(2.8*unit))
    return image

def artwork_curve(args):
    # Preserve midtones and white. Compress only the low end of the gray scale.
    values = np.arange(256,dtype=np.float32)/255
    values = np.clip((np.power(values,args.gamma)-.5)*args.contrast+.5+args.brightness/255,0,1)*255
    if args.black_point:
        values = np.interp(values,[0,args.black_point,96,255],[0,0,96,255])
    return np.rint(values).astype(np.uint8).tolist()

def prepare_artwork(args, doc, entry, geo):
    # Round the canvas only. Its integer dimensions must never define PDF scale.
    px_per_pt_x = px_per_pt_y = args.dpi/72
    canvas_size = tuple(int(geo[k]*args.dpi/72+.5) for k in ('width','height'))
    if canvas_size[0]*canvas_size[1] > 160_000_000:
        raise ValueError('Raster exceeds memory limit; choose dpi=360')
    layout = entry['layout']
    if entry['original_page'] is None:
        im = special_image(args,args.dpi)
        if args.rotate: im = im.rotate(-args.rotate,expand=True)
        size = (round(layout['width']*px_per_pt_x),round(layout['height']*px_per_pt_y))
        im = im.resize(size,Image.Resampling.LANCZOS)
    else:
        page = doc[entry['original_page']-1]
        box = fitz.Rect(entry['box'])
        # PyMuPDF provides the page's own rotation; rotate= is an additional turn.
        sx,sy = layout['scale_x'],layout['scale_y']
        rx,ry = (sy*px_per_pt_y,sx*px_per_pt_x) if args.rotate in (90,270) else (sx*px_per_pt_x,sy*px_per_pt_y)
        matrix = fitz.Matrix(rx,ry).pretranslate(-box.x0,-box.y0)
        pix = page.get_pixmap(matrix=matrix,clip=box,colorspace=fitz.csGRAY,alpha=False)
        im = Image.frombytes('L',(pix.width,pix.height),pix.samples)
        if args.rotate: im = im.rotate(-args.rotate,expand=True)
        # Never resample to fit: at most one excess pixel comes from clip rounding.
        expected = (round(layout['width']*px_per_pt_x),round(layout['height']*px_per_pt_y))
        if abs(im.width-expected[0])>2 or abs(im.height-expected[1])>2:
            raise ValueError('Unexpected renderer geometry; refusing resampling')
    # Density patches must retain their levels even if artwork tone controls
    # were supplied. Thresholding a chart would collapse the comparison.
    x = round((layout['x']-geo['left'])*px_per_pt_x)
    y = round((layout['y']-geo['top'])*px_per_pt_y)
    def checked_bounds(image):
        bounds = image.point([255]*255+[0]).getbbox()
        if not bounds: raise ValueError('No visible artwork in selected box')
        if args.borderless:
            # Overscan is for the driver only. Reject ink outside the sheet
            # even when the wider borderless raster would contain it.
            sw,sh = entry['sheet_size_points']
            ox,oy = round(layout['x']*px_per_pt_x),round(layout['y']*px_per_pt_y)
            if (ox+bounds[0]<0 or oy+bounds[1]<0 or ox+bounds[2]>math.ceil(sw*px_per_pt_x)
                    or oy+bounds[3]>math.ceil(sh*px_per_pt_y)):
                raise ValueError('Ink would extend off the sheet. Check calibration, offsets or paper size.')
        if (x+bounds[0]<0 or y+bounds[1]<0 or x+bounds[2]>canvas_size[0] or y+bounds[3]>canvas_size[1]):
            raise MarginOverflow(f"Page {entry['original_page'] or 'chart'} has ink outside the printable area. "
                             "Use borderless=yes without white_margins, or a larger sheet. Nothing was clipped.")
        return bounds
    if args.white_margins or args.borderless:
        # Even a faint crop mark erased by thresholding must block a margin crop.
        checked_bounds(im)
    entry['tone_adjustments_applied'] = not (args.test_chart or args.edge_test)
    if entry['tone_adjustments_applied']:
        hist = im.histogram()
        dominant = max(range(128),key=hist.__getitem__)
        curve = artwork_curve(args)
        if hist[dominant]:
            entry['dominant_dark_gray'] = dominant
            entry['dominant_dark_raw_k_8bit'] = ink_lut(args.max_ink)[curve[dominant]] if args.tone=='continuous' else None
        im = im.point(curve)
        if args.tone == 'threshold': im = im.point(lambda v:255 if v>=args.threshold else 0,mode='1').convert('L')
        elif args.tone == 'dither': im = im.convert('1',dither=Image.Dither.FLOYDSTEINBERG).convert('L')
    bounds = checked_bounds(im) if args.white_margins or args.edge_test or args.borderless else im.point([255]*255+[0]).getbbox()
    if bounds:
        entry['ink_bounds_mm'] = [
            round(((v+origin)/density+off)/MM,3)
            for v,origin,density,off in zip(bounds,(x,y)*2,(px_per_pt_x,px_per_pt_y)*2,(geo['left'],geo['top'])*2)]
        if args.borderless:
            entry['borderless_quality_zones_touched'] = [
                edge for edge,touched in [('top',entry['ink_bounds_mm'][1] < 44),
                                         ('bottom',entry['ink_bounds_mm'][3] > geo['paper_height']/MM-40)] if touched]
    if args.white_margins or args.edge_test:
        entry['excluded_pixels_all_white'] = True
    if args.white_margins or args.edge_test or args.borderless:
        # Intersect after checking ink. Pillow crop pads out-of-image regions
        # with black, so leave unused canvas space to the white background.
        left,top=max(0,-x),max(0,-y)
        im=im.crop((left,top,min(im.width,canvas_size[0]-x),min(im.height,canvas_size[1]-y)))
        x,y=x+left,y+top
    return im,x,y,canvas_size

def audit_page(data, args, entry):
    return audit(data, expected_feeder=args.source, expected_direction=args.direction,
                 expected_media=args.media, expected_dpi=args.dpi,
                 expected_borderless=entry['border_mode']=='borderless')

def render_page(args, artwork, entry, geo, options, target):
    im,x,y,canvas_size=artwork
    px_per_pt_x = px_per_pt_y = args.dpi/72
    layout=entry['layout']
    canvas = Image.new('L',canvas_size,255)
    if x<0 or y<0 or x+im.width>canvas.width or y+im.height>canvas.height:
        raise ValueError('Raster placement would clip; no stream generated')
    canvas.paste(im,(x,y))
    entry['raster_geometry_tolerance_mm'] = 2*25.4/args.dpi
    if args.marks:
        draw = ImageDraw.Draw(canvas)
        entry['cross_centers_on_sheet_mm'] = []
        gap = 5*MM
        for mx,my in [(layout['x']-gap,layout['y']-gap),(layout['x']+layout['width']+gap,layout['y']-gap),
                      (layout['x']-gap,layout['y']+layout['height']+gap),(layout['x']+layout['width']+gap,layout['y']+layout['height']+gap)]:
            cx,cy = round((mx-geo['left'])*px_per_pt_x),round((my-geo['top'])*px_per_pt_y)
            dx,dy = round(2*MM*px_per_pt_x),round(2*MM*px_per_pt_y)
            draw.line((cx-dx,cy,cx+dx,cy),fill=0,width=max(1,round(.2*MM*px_per_pt_x)))
            draw.line((cx,cy-dy,cx,cy+dy),fill=0,width=max(1,round(.2*MM*px_per_pt_y)))
            entry['cross_centers_on_sheet_mm'].append([mx/MM,my/MM])
    lookup = ink_lut(args.max_ink)
    entry['raw_k_maximum_8bit'] = lookup[0]
    entry['raw_k_drive_fraction'] = args.max_ink
    if args.test_chart:
        entry['density_patch_raw_drive_fractions'] = density_levels(args.max_ink)
        entry['density_patch_raw_values_8bit'] = [lookup[round(255*(1-a/args.max_ink))] for a in density_levels(args.max_ink)]
    ink = canvas.point(lookup).tobytes()
    with tempfile.TemporaryDirectory(prefix='l8180-exact-') as tmp:
        pgm = Path(tmp)/'input.pgm'
        with pgm.open('wb') as f:
            f.write(f'P5\n{canvas.width} {canvas.height}\n255\n'.encode())
            f.write(ink)
        del ink
        with target.open('xb') as out:
            subprocess.run([str(ROOT/'pigment_raster'),*options,'--job-mode',str(pgm)],stdout=out,check=True)
    result = audit_page(target.read_bytes(),args,entry)
    entry['audit'] = result
    preview = Image.new('L',(round(geo['paper_width']*2),round(geo['paper_height']*2)),255)
    canvas.thumbnail((round(geo['width']*2),round(geo['height']*2)))
    preview.paste(canvas,(round(geo['left']*2),round(geo['top']*2)))
    preview.thumbnail((1100,1500))
    preview.save(target.with_suffix('.png'))
    target.with_suffix('.json').write_text(json.dumps(entry,indent=2))

def render_pages(args,doc,entries,paper,targets):
    # PyMuPDF stays on one thread. Only independent PIL canvases and native
    # Gutenprint processes run concurrently. Never queue a whole PDF in RAM.
    largest=max(e['geometry_points']['width']*e['geometry_points']['height']
                for e in entries)*(args.dpi/72)**2
    workers=min(len(entries),max(1,(os.cpu_count() or 2)//2),3 if largest<=60_000_000 else 1)
    pending=[]
    def finish():
        entry,target,future=pending.pop(0)
        future.result()
        entry['stream']=str(target)
        if entry.get('borderless_quality_zones_touched'):
            print('Ink reaches the L8180 borderless reduced-quality zones at the '+
                  ' and '.join(entry['borderless_quality_zones_touched'])+' of the sheet.')
        print(f"Audited page {entry['original_page'] or 'chart'}: channel 0 only",flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for entry,target in zip(entries,targets,strict=True):
            if len(pending)==workers: finish()
            effective=page_args(args,entry['border_mode'])
            geo=entry['geometry_points']
            artwork=prepare_artwork(effective,doc,entry,geo)
            future=pool.submit(render_page,effective,artwork,entry,geo,native_options(effective,paper),target)
            pending.append((entry,target,future))
            del artwork
        while pending: finish()
    return workers


def sheet_plan(report,args):
    return print_batch.plan(report['pages'],report['sequence_entry_indices'],args.batch,args.source)


def transmit(report,manifest,targets,args):
    """Send only the reviewed, audited bytes, once per requested sheet."""
    if report['status'] != 'prepared' or report['sent_pages']:
        raise ValueError('Only an unsent, prepared job can be transmitted')
    host, port = validate_endpoint(args.send_to or args.host, args.port, required=True)
    entries = report['pages']
    pages = print_batch.ReviewedPages(entries,targets,lambda data,e:audit_page(data,args,e))
    sheets = sheet_plan(report,args)
    if print_batch.describe(sheets)!=report['batch']:
        raise ValueError('Print plan changed since review.')
    report['status'] = 'transmitting'
    report['transport'] = f'{host}:{port}'
    manifest.write_text(json.dumps(report,indent=2))
    try:
        with socket.create_connection((host,port),timeout=15) as connection:
            connection.settimeout(120)
            for sheet in sheets:
                connection.sendall(pages.payload(sheet))
                report['sent_pages'] += 1
                manifest.write_text(json.dumps(report,indent=2))
    except (ValueError, OSError):
        report['status'] = 'transmission_failed_partial_job_possible'
        manifest.write_text(json.dumps(report,indent=2))
        raise RuntimeError('Transmission failed. Some bytes may have reached the printer. No automatic retry.')
    report['status'] = 'transmitted_output_unverified'
    manifest.write_text(json.dumps(report,indent=2))
    print('Bytes transmitted; inspect physical output. Cancel direct jobs on the printer screen.')

def main(argv=None):
    started = perf_counter()
    p = parser()
    args = p.parse_args(normalize(sys.argv[1:] if argv is None else argv))
    if args.list_feeders:
        for name,(_,label,pp,_) in FEEDERS.items(): print(f'{name}: {label}; PP={pp}')
        print('auto (default) sends real Auto Select; actual tray is chosen by the printer.')
        print('Cassette 1: 4x6/5x7; Cassette 2: up to A4/Letter. Rear slot: 20 mm bottom margin, no borderless.')
        print('Commands match offline Epson driver captures; physical feeder operation remains untested.')
        print('Use the same feeder for calibration and production. No job prepared or sent.')
        return
    check_values(p,args)
    chart = args.calibration or args.test_chart or args.edge_test
    filename = args.file or args.pdf or DEFAULT_PDF
    if not chart and not filename:
        p.error('Choose a PDF file with file=PATH or pass its path as an argument.')
    source = Path(filename).expanduser().resolve() if not chart else None
    source_bytes = None if chart else source.read_bytes()
    with fitz.open() if source_bytes is None else fitz.open(stream=source_bytes,filetype='pdf') as doc:
        if doc.needs_pass: p.error('Use an unlocked PDF')
        paper,geo,_,entries = plan_job(args,doc)
        modes = {e['border_mode'] for e in entries}
        sequence = (list(range(len(entries)))*args.copies if args.collate else
                    [i for i in range(len(entries)) for _ in range(args.copies)])
        report = {'source':None if source_bytes is None else str(source),
                  'pass_multiplier':PASS_MULTIPLIER[args.quality],
                  'source_sha256':None if source_bytes is None else hashlib.sha256(source_bytes).hexdigest(),
                  'paper':paper,'geometry_points':geo,
                  'border_mode':next(iter(modes)) if len(modes)==1 else 'mixed','box':args.box,'controls':vars(args),
                  'feeder_requested':args.source,'feeder_mode':resolve_feeder(args.source),
                  'feeder_selected':None if args.source == 'auto' else args.source,
                  'feeder_pp_payload_hex':FEEDERS[args.source][2],
                  'feeder_selection_policy':'printer Auto Select' if args.source == 'auto' else 'explicit named paper path',
                  'physical_feeder_verified':False,
                  'pages':entries,'sequence_entry_indices':sequence,
                  'raw_k_maximum_8bit':round(args.max_ink*255),
                  'density_status':'uncalibrated; choose drive using a physical density chart',
                  'sent_pages':0,'physical_dimensions_verified':False,
                  'ink_scope':'Audited channel-0 raster commands; firmware maintenance unverified'}
        print(f'Paper: {paper}; feeder: {resolve_feeder(args.source)} (requested {args.source}); {args.dpi} DPI; direction: {args.direction}')
        print(f'Media {args.media}, quality {args.quality} ({PASS_MULTIPLIER[args.quality]}x passes), black point {args.black_point if not (args.edge_test or args.test_chart) else "bypassed"}')
        if 'white_margins' in modes: print('White margins verified at print resolution before and after tone controls.')
        if args.edge_test: print('Identical patches at top, middle and bottom. Compare the same column after drying.')
        print(f'Pigment K raw drive: {args.max_ink:.1%} maximum ({round(args.max_ink*255)}/255); not ink-tank level or calibrated optical density.')
        if args.test_chart:
            print('Density patches: '+', '.join(f'{a:.0%} raw' for a in density_levels(args.max_ink))+'; artwork tone controls bypassed.')
        if args.source == 'auto': print('Auto Select: the printer chooses the actual tray; no host tray-content detection.',flush=True)
        if args.source == 'rear-slot': print('Rear straight-through slot: one sheet; load when the printer prompts.',flush=True)
        for entry in entries:
            l = entry['layout']
            print(f"Page {entry['original_page'] or 'chart'}: {entry['border_mode']}, {l['scale_x']*100:.6f}% X / {l['scale_y']*100:.6f}% Y, "
                  f"origin {entry['placement_mm'][0]:.3f},{entry['placement_mm'][1]:.3f} mm, "
                  f"size {entry['printed_size_mm'][0]:.3f} x {entry['printed_size_mm'][1]:.3f} mm")
            if 'border_reason' in entry:
                print(f"  {entry['border_reason']}. Using borderless to retain the artwork.")
        if args.x_correction != 100 or args.y_correction != 100:
            print('Axis calibration active. Check the corrected dimensions before cutting.')
        print(f'{len(sequence)} sheet(s); physical size/position require calibration.',flush=True)
        if 'borderless' in modes: print('EXPERIMENTAL BORDERLESS: no expansion requested; physical edges/registration are unverified.',flush=True)
        if args.preflight_only:
            print(json.dumps(report,indent=2)); return
        if args.output:
            target = Path(args.output).expanduser().resolve()
            if any(target.with_suffix(ext).exists() for ext in ('.escp2','.png','.json','.job.json')):
                p.error('Output or companion file already exists; choose a new filename')
            target.parent.mkdir(parents=True,exist_ok=True)
            jobdir = target.parent
            manifest = target.with_suffix('.job.json')
            if manifest.exists(): p.error('Job manifest already exists')
            targets = [target]
        else:
            jobdir = Path(args.output_dir).expanduser().resolve() if args.output_dir else ROOT/'output/jobs'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            jobdir.mkdir(parents=True,exist_ok=False)
            manifest = jobdir/'job.json'
            targets = [jobdir/f"page-{e['original_page'] or 'chart'}.escp2" for e in entries]
        report['status'] = 'preparing'
        manifest.write_text(json.dumps(report,indent=2))
        try:
            report['render_workers']=render_pages(args,doc,entries,paper,targets)
            report['batch']=print_batch.describe(sheet_plan(report,args))
            report['preparation_seconds']=round(perf_counter()-started,3)
            print(f"Printer jobs: {report['batch']['jobs']} for {len(sequence)} sheet(s) "
                  f"over one connection. Prepared in {report['preparation_seconds']:.2f} s.",flush=True)
        except Exception as exc:
            report['status'] = 'preparation_failed_nothing_sent'
            report['error'] = str(exc)
            manifest.write_text(json.dumps(report,indent=2))
            raise
        # All pages were audited by the render workers. Recheck the exact
        # reviewed files in transmit() before any printer connection.
        report['status'] = 'prepared'
        manifest.write_text(json.dumps(report,indent=2))
        print('Job record: '+str(manifest),flush=True)
        if args.submit or args.send_to:
            transmit(report,manifest,targets,args)
        else: print('Prepared only. Nothing printed. Add print=yes or --print to transmit.')

if __name__ == '__main__':
    try: main()
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError) as exc:
        print('Error: '+str(exc),file=sys.stderr)
        sys.exit(2)
