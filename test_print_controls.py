# SPDX-License-Identifier: AGPL-3.0-or-later
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
import pymupdf as fitz
import numpy as np
from print_black_cli import artwork_curve, prepare_artwork, edge_test_image
from print_black_cli import normalize, parser, plan_job, main, native_options, resolve_feeder, geometry, ink_lut, density_levels, special_image
from print_layout import MM, place, selected_box, point_on_sheet

GEO = {'left':9,'top':9,'width':824,'height':1173,'paper_width':842,'paper_height':1191,'dpi':720}

class PrintControlTests(unittest.TestCase):
    def test_page_defaults_and_strict_overrides(self):
        args=parser().parse_args([])
        self.assertEqual((args.quality,args.media,args.borderless,args.white_margins),
                         ('smooth','matte',None,None))
        with fitz.open() as doc:
            page=doc.new_page(width=210*MM,height=297*MM)
            page.draw_rect(fitz.Rect(72,72,144,144),color=None,fill=(0,))
            def plan(*options):
                a=parser().parse_args(normalize(['paper=A4','dpi=360',*options]))
                return plan_job(a,doc)[3][0]
            self.assertEqual(plan('borderless=no')['border_mode'],'white_margins')
            self.assertEqual(plan('borderless=yes')['border_mode'],'borderless')
            self.assertEqual(plan('white_margins=no')['border_mode'],'borderless')
            page.draw_line((1,10),(1,20),color=(.92,),width=.25)
            self.assertEqual(plan('tone=threshold')['border_mode'],'borderless')
            for option in ['borderless=no','white_margins=yes','feeder=rear-slot','offset_x=-2']:
                with self.subTest(option=option), self.assertRaises(ValueError): plan(option)

    def test_reject_resize_before_reading_pdf_or_connecting(self):
        with patch('print_black_cli.fitz.open') as pdf,patch('print_black_cli.socket.create_connection') as connection:
            for flag in ('fit=yes','scale=99','scale=101'):
                with self.assertRaises(SystemExit): main([flag])
            pdf.assert_not_called()
            connection.assert_not_called()

    def test_one_inch_label_on_larger_sheet(self):
        with fitz.open() as doc:
            page=doc.new_page(width=72,height=72)
            page.draw_rect(page.rect,fill=(0,),color=None)
            for flag in ('borderless=yes','white_margins=yes','borderless=no'):
                args=parser().parse_args(normalize([flag,'paper=A4','position=center']))
                _,geo,_,entries=plan_job(args,doc)
                im,_,_,_=prepare_artwork(args,doc,entries[0],geo)
                self.assertEqual(im.size,(720,720))
                self.assertEqual(entries[0]['printed_size_mm'],[25.4,25.4])

    def test_mixed_job_one_inch_square_in_actual_printer_commands(self):
        from audit_escp2 import audit
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'squares.pdf'
            with fitz.open() as doc:
                for edge in (False,True):
                    page=doc.new_page(width=288,height=432)
                    page.draw_rect(fitz.Rect(72,72,144,144),fill=(0,),color=None)
                    if edge: page.draw_rect(fitz.Rect(1,20,4,30),fill=(0,),color=None)
                doc.save(path)
            for quality,dpi in ((q,d) for q in ('standard','smooth','fine') for d in (360,720)):
                folder=Path(tmp)/f'{quality}-{dpi}'
                main([str(path),'paper=4x6','page=all','copies=2',f'quality={quality}',f'dpi={dpi}',f'output_dir={folder}'])
                job=json.loads((folder/'job.json').read_text())
                self.assertEqual(job['sequence_entry_indices'],[0,1,0,1])
                self.assertEqual(job['border_mode'],'mixed')
                self.assertEqual([e['border_mode'] for e in job['pages']],['white_margins','borderless'])
                for i,entry in enumerate(job['pages']):
                    self.assertEqual(entry['placement_mm'],[0,0])
                    y=0
                    xs,ys=[],[]
                    def observe(code,payload):
                        nonlocal y
                        if code==b'v': y+=int.from_bytes(payload,'little',signed=True)
                        if code!=b'raster': return
                        bits,w,h,raw=payload
                        self.assertEqual(bits,2)
                        packed=np.frombuffer(raw,np.uint8).reshape(h,w)
                        dots=((packed[:,:,None]>>np.array([6,4,2,0],np.uint8))&3).reshape(h,-1)
                        # Ignore the extra edge mark. Nozzles are 1/180 inch apart.
                        rows,cols=np.nonzero(dots[:,dpi//2:])
                        if cols.size:
                            xs.extend([cols.min(),cols.max()])
                            ys.extend([y+rows.min()*(dpi//180),y+rows.max()*(dpi//180)])
                    data=Path(entry['stream']).read_bytes()
                    audit(data,expected_media='matte',expected_dpi=dpi,expected_borderless=bool(i),observe=observe)
                    self.assertEqual((max(xs)-min(xs)+1,max(ys)-min(ys)+1),(dpi,dpi))
                    with self.assertRaisesRegex(ValueError,'Border commands'):
                        audit(data,expected_borderless=not i)
                    with self.assertRaisesRegex(ValueError,'spacing'):
                        audit(data,expected_dpi=1080-dpi)

    def test_calibration_square_line_centers(self):
        args=parser().parse_args(['--calibration'])
        for dpi in (360,720):
            image=np.asarray(special_image(args,dpi))
            mid=round(49*dpi/25.4)+dpi//2
            for line in (image[mid,:],image[:,mid]):
                # Limit the sample to the square, above the printed caption.
                radius=dpi//2+round(dpi/25.4)
                ink=np.flatnonzero(line[mid-radius:mid+radius]==0)
                left,right=np.split(ink,np.where(np.diff(ink)>1)[0]+1)
                self.assertEqual(right.mean()-left.mean(),dpi)

    def test_matte_profile_changes_media_command_and_keeps_pigment_only(self):
        from audit_escp2 import audit
        with tempfile.TemporaryDirectory() as tmp:
            pgm=Path(tmp)/'ink.pgm'
            pgm.write_bytes(b'P5\n16 16\n255\n'+bytes([100])*256)
            args=parser().parse_args(normalize(['media=matte','quality=smooth','feeder=rear']))
            data=subprocess.check_output([str(Path(__file__).parent/'pigment_raster'),
                                          *native_options(args,'70x100mm'),str(pgm)])
            result=audit(data,'rear','bi',expected_media='matte')
            self.assertEqual(result['print_method_hex'],['54'])
            self.assertEqual(list(result['raster_packets_by_channel']),[0])
            with self.assertRaisesRegex(ValueError,'Media mismatch'):
                audit(data,expected_media='plain')

    def test_black_point_lifts_label_background_without_flattening_detail(self):
        curve=artwork_curve(parser().parse_args(normalize(['black_point=25'])))
        self.assertEqual([curve[x] for x in (0,13,25,96,192,255)],[0,0,0,96,192,255])
        self.assertEqual(sorted(curve),curve)
        self.assertEqual(artwork_curve(parser().parse_args([])),list(range(256)))

    def test_white_margin_preserves_origin_and_checks_faint_edge_marks(self):
        args=parser().parse_args(['--paper','A4','--white-margins','--dpi','360'])
        args.position='sheet-origin'
        with fitz.open() as doc:
            page=doc.new_page(width=210*MM,height=297*MM)
            page.draw_rect(fitz.Rect(50*MM,70*MM,85*MM,95*MM),color=None,fill=(0,))
            _,geo,_,entries=plan_job(args,doc)
            im,x,y,_=prepare_artwork(args,doc,entries[0],geo)
            self.assertEqual((x,y),(0,0))
            self.assertAlmostEqual(entries[0]['ink_bounds_mm'][0],50,delta=.08)
            self.assertAlmostEqual(entries[0]['ink_bounds_mm'][1],70,delta=.08)
            self.assertEqual(im.getpixel((round((51*MM-geo['left'])*5),round((71*MM-geo['top'])*5))),0)
            page.draw_line((1,10),(1,20),color=(.92,),width=.25)
            args.tone='threshold'
            with self.assertRaisesRegex(ValueError,'outside the printable area'):
                plan_job(args,doc)

    def test_edge_test_repeats_identical_values(self):
        im=edge_test_image(360)
        for top in (10,133.5,257):
            self.assertEqual([im.getpixel((round((22+i*46)*360/25.4),round((top+10)*360/25.4)))
                              for i in range(4)],[0,13,25,64])

    def test_pass_modes_preserve_every_dot_including_leading_and_trailing_rows(self):
        from audit_escp2 import audit
        root=Path(__file__).parent
        with tempfile.TemporaryDirectory() as tmp:
            pgm=Path(tmp)/'input.pgm'
            pgm.write_bytes(b'P5\n100 150\n255\n'+(bytes(12)+bytes([115])*36+bytes([128])*40+bytes(12))*150)
            counts=[]
            for quality in ('standard','smooth','fine'):
                args=parser().parse_args(['--quality',quality])
                options=native_options(args,'80x130mm')
                data=subprocess.check_output([str(root/'pigment_raster'),*options,str(pgm)])
                y=0
                out=None
                def observe(code,payload):
                    nonlocal y,out
                    if code==b'v': y+=int.from_bytes(payload,'little',signed=True)
                    if code==b'D': self.assertEqual(payload.hex(),'40385014')
                    if code==b'U': self.assertEqual(payload.hex(),'0808088016')
                    if code==b'raster':
                        bits,w,h,raw=payload
                        self.assertEqual(bits,2)
                        if out is None: out=np.zeros((4500,w),np.uint8)
                        # D specifies 80/14400 inch nozzle spacing = four 720 dpi rows.
                        rows=out[y:y+4*h:4]
                        dots=np.frombuffer(raw,dtype=np.uint8).reshape(h,w)
                        self.assertFalse(np.any(rows & dots))
                        rows |= dots
                result=audit(data,expected_feeder='auto',expected_direction='bi',observe=observe)
                counts.append(result['raster_packets_by_channel'][0])
                if quality=='standard': baseline=out
                else: np.testing.assert_array_equal(out,baseline)
            self.assertTrue(counts[0]<counts[1]<counts[2])

    def test_faster_default_keeps_resolution_halftoning_ink_and_scale(self):
        args=parser().parse_args([])
        self.assertEqual((args.dpi,args.direction,args.dither,args.max_ink,args.scale),
                         (720,'bi','EvenTone',.5,100))
        options=native_options(args,'A4')
        self.assertEqual(options[options.index('--direction')+1],'Bidirectional')
        explicit=parser().parse_args(normalize(['direction=uni']))
        options=native_options(explicit,'A4')
        self.assertEqual(options[options.index('--direction')+1],'Unidirectional')

    def test_bidirectional_changes_only_direction_byte_in_native_stream(self):
        from audit_escp2 import audit
        root=Path(__file__).parent
        with tempfile.TemporaryDirectory() as tmp:
            pgm=Path(tmp)/'input.pgm'
            pixels=bytearray(50*50)
            for y in range(20,30): pixels[y*50+20:y*50+30]=bytes([128])*10
            pgm.write_bytes(b'P5\n50 50\n255\n'+pixels)
            streams={}
            geos={}
            for direction in ('uni','bi'):
                args=parser().parse_args(['--direction',direction,'--feeder','rear'])
                geos[direction],options=geometry(args,'5x7')
                data=subprocess.check_output([str(root/'pigment_raster'),*options,str(pgm)])
                result=audit(data,expected_feeder='rear',expected_direction=direction)
                self.assertEqual(list(result['raster_packets_by_channel']),[0])
                streams[direction]=data
            self.assertEqual(geos['uni'],geos['bi'])
            a,b=streams['uni'],streams['bi']
            self.assertEqual(len(a),len(b))
            diffs=[i for i in range(len(a)) if a[i]!=b[i]]
            self.assertEqual(len(diffs),1)
            i=diffs[0]
            self.assertEqual(a[i-2:i+1],b'\x1bU\x01')
            self.assertEqual(b[i-2:i+1],b'\x1bU\x00')

    def test_raw_density_is_not_clamped_to_old_ten_percent_limit(self):
        self.assertEqual(parser().parse_args([]).max_ink,.5)
        self.assertEqual(ink_lut(.05)[0],13)
        self.assertEqual(ink_lut(.5)[0],128)
        self.assertEqual(ink_lut(1)[0],255)
        self.assertEqual(ink_lut(.5)[255],0)
        self.assertEqual(ink_lut(.5)[128],64)
        for amount in (0,1.01,-.1,float('nan'),.00001):
            with self.subTest(amount=amount),self.assertRaises(ValueError): ink_lut(amount)

    def test_density_chart_has_five_increasing_raw_levels(self):
        args=parser().parse_args([])
        levels=density_levels(args.max_ink)
        self.assertEqual(levels,[.1,.2,.3,.4,.5])
        im=special_image(args,360)
        lookup=ink_lut(args.max_ink)
        values=[lookup[im.getpixel((round((12.5+i*23)*360/25.4),round(22.5*360/25.4)))] for i in range(5)]
        self.assertEqual(values,[26,51,77,102,128])

    def test_feeder_defaults_aliases_and_native_mapping(self):
        p=parser()
        args=p.parse_args([])
        self.assertEqual(args.source,'auto')
        self.assertEqual(resolve_feeder(args.source),'auto')
        options=native_options(args,'A4')
        self.assertEqual(options[options.index('--source')+1],'Auto')
        for flag in ('--feeder','--source'):
            args=p.parse_args([flag,'cassette2'])
            options=native_options(args,'A4')
            self.assertEqual(options[options.index('--source')+1],'Cassette2')
        args=p.parse_args(normalize(['feeder=rear']))
        self.assertEqual(args.source,'rear')
        for alias in ('cassette-1','Cassette 1','cassette_1'):
            self.assertEqual(p.parse_args(['--feeder',alias]).source,'cassette1')
        self.assertEqual(p.parse_args(['--feeder','Rear Paper Feed Slot']).source,'rear-slot')

    def test_cassette_invalid_paper_refused(self):
        for feeder,paper in [('cassette1','A4'),('cassette2','A3')]:
            args=parser().parse_args(['--feeder',feeder])
            with self.assertRaises(ValueError): geometry(args,paper)
        args=parser().parse_args(['--feeder','cassette1'])
        geo,_=geometry(args,'5x7')
        self.assertAlmostEqual(geo['paper_width']/MM,127,places=3)

    def test_rear_slot_margin_and_borderless_refusal(self):
        args=parser().parse_args(['--feeder','rear-slot'])
        geo,_=geometry(args,'A4')
        self.assertAlmostEqual((geo['paper_height']-geo['top']-geo['height'])/MM,20)
        args.borderless=True
        with self.assertRaises(ValueError): geometry(args,'A4')

    def test_native_streams_use_captured_feeder_commands_and_k_only(self):
        from audit_escp2 import audit
        from feeders import FEEDERS
        root=Path(__file__).parent
        captured_payloads = {'auto':'0001ff', 'cassette1':'000101', 'cassette2':'000102', 'rear':'000100', 'rear-slot':'000200'}
        with tempfile.TemporaryDirectory() as tmp:
            pgm=Path(tmp)/'input.pgm'
            pixels=bytearray(50*50)
            # Drive values above the previous native cap must work for every
            # feeder and still produce no non-K raster packets.
            for y in range(20,30): pixels[y*50+20:y*50+30]=bytes([128])*10
            pgm.write_bytes(b'P5\n50 50\n255\n'+pixels)
            for name in FEEDERS:
                with self.subTest(feeder=name):
                    captured = [captured_payloads[name]]
                    self.assertEqual(captured,[FEEDERS[name][2]])
                    args=parser().parse_args(['--feeder',name,'--dpi','360'])
                    options=native_options(args,'5x7' if name=='cassette1' else 'A4')
                    data=subprocess.check_output([str(root/'pigment_raster'),*options,str(pgm)])
                    result=audit(data,expected_feeder=name,expected_direction=args.direction)
                    self.assertEqual(list(result['raster_packets_by_channel']),[0])
                    self.assertEqual(result['paper_path_payloads_hex'],captured)

    def test_invalid_source_fails_before_pdf_or_transport(self):
        with patch('print_black_cli.fitz.open') as pdf,patch('print_black_cli.socket.create_connection') as connection:
            with self.assertRaises(SystemExit): main(['--feeder','front'])
            pdf.assert_not_called()
            connection.assert_not_called()

    def test_list_feeders_never_reads_pdf_or_connects(self):
        with patch('print_black_cli.fitz.open') as pdf,patch('print_black_cli.socket.create_connection') as connection:
            main(['--list-feeders'])
            pdf.assert_not_called()
            connection.assert_not_called()

    def test_key_value_is_data_not_shell(self):
        self.assertEqual(normalize(['page=1-3,5','file=/tmp/a $(whoami).pdf','print=no']),
                         ['--pages','1-3,5','--file','/tmp/a $(whoami).pdf'])

    def test_negative_origin_pdf_boxes(self):
        with fitz.open() as doc:
            page = doc.new_page(width=613.2756,height=859.8898)
            doc.xref_set_key(page.xref,'MediaBox','[-9 -9 604.2756 850.8898]')
            doc.xref_set_key(page.xref,'CropBox','[-9 -9 604.2756 850.8898]')
            doc.xref_set_key(page.xref,'TrimBox','[0 0 595.2756 841.8898]')
            page = doc.reload_page(page)
            media,trim = selected_box(doc,page,'media'),selected_box(doc,page,'trim')
            self.assertAlmostEqual(media.width/MM,216.35,places=3)
            self.assertAlmostEqual(trim.width/MM,210,places=3)
            self.assertAlmostEqual(trim.x0/MM,3.175,places=3)
            self.assertAlmostEqual(trim.y0/MM,3.175,places=3)

    def test_exact_and_explicit_fit(self):
        layout=place(210*MM,297*MM,GEO)
        self.assertEqual(layout['scale_x'],1)
        small={**GEO,'width':577,'height':824}
        with self.assertRaises(ValueError): place(210*MM,297*MM,small)
        self.assertLess(place(210*MM,297*MM,small,fit=True)['scale_x'],1)

    def test_offsets_corrections_and_rotation_mapping(self):
        box=fitz.Rect(9,9,109,29)
        layout=place(20,100,GEO,offset_x=2,offset_y=3,scale_x=1.002,scale_y=.999)
        point=point_on_sheet((9,9),box,90,layout)
        self.assertAlmostEqual(point[0],layout['x']+20*1.002)
        self.assertAlmostEqual(point[1],layout['y'])

    def test_marks_need_reserved_space(self):
        with self.assertRaises(ValueError): place(820,1160,GEO,marks=True)
        layout=place(200,200,GEO,marks=True)
        self.assertGreater(layout['x'],GEO['left'])

    def test_page_selection_reverse_and_subset(self):
        with fitz.open() as doc:
            for _ in range(6): doc.new_page(width=100,height=100)
            args=parser().parse_args(['--pages','1-4,6','--subset','even','--reverse'])
            args.position='top-left'
            with patch('print_black_cli.geometry',return_value=(GEO,[])):
                _,_,_,entries=plan_job(args,doc)
            self.assertEqual([e['original_page'] for e in entries],[6,4,2])

    def test_bad_page_preflight_never_connects(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'labels.pdf'
            with fitz.open() as doc:
                doc.new_page(width=210*MM,height=297*MM)
                doc.save(path)
            small={**GEO,'width':577,'height':824}
            with patch('print_black_cli.geometry',return_value=(small,[])),patch('print_black_cli.socket.create_connection') as connection:
                with self.assertRaises(ValueError): main([str(path),'--paper','A4','--print','--host','printer.example'])
                connection.assert_not_called()

    def test_all_selected_pages_checked_before_send(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'mixed.pdf'
            with fitz.open() as doc:
                doc.new_page(width=100,height=100)
                doc.new_page(width=2000,height=2000)
                doc.save(path)
            with patch('print_black_cli.geometry',return_value=(GEO,[])),patch('print_black_cli.socket.create_connection') as connection:
                with self.assertRaises(ValueError): main([str(path),'--pages','all','--paper','A3','--print','--host','printer.example'])
                connection.assert_not_called()

    def test_prepared_a4_stream_exact_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'labels.pdf'
            with fitz.open() as doc:
                page=doc.new_page(width=210*MM,height=297*MM)
                page.draw_rect(fitz.Rect(72,72,144,144),fill=(0,),color=None)
                doc.save(path)
            out=Path(tmp)/'job'
            main([str(path),'paper=A4','dpi=360',f'output_dir={out}'])
            report=json.loads((out/'job.json').read_text())
            page=report['pages'][0]
            self.assertEqual(page['layout']['scale_x'],1)
            self.assertEqual(page['layout']['scale_y'],1)
            self.assertEqual(page['placement_mm'],[0,0])
            self.assertAlmostEqual(page['printed_size_mm'][0],210,places=3)
            self.assertAlmostEqual(page['printed_size_mm'][1],297,places=3)
            self.assertEqual(set(page['audit']['raster_packets_by_channel']),{'0'})
            self.assertEqual(report['sent_pages'],0)

if __name__ == '__main__': unittest.main()
