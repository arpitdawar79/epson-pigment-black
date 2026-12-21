# SPDX-License-Identifier: AGPL-3.0-or-later
"""Native Gutenprint is the reference for the multi-sheet wire format."""
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from audit_escp2 import audit
from print_batch import plan, describe, ReviewedPages
from test_audit import stream

RENDERER=str(Path(__file__).parent/'pigment_raster')


class BatchTests(unittest.TestCase):
    def test_native_multi_page_equivalence(self):
        with tempfile.TemporaryDirectory() as folder:
            files=[Path(folder)/f'{i}.pgm' for i in range(2)]
            for i,path in enumerate(files):
                # Different first printed rows and different ink locations.
                data=bytearray(48*64)
                for y in range(12+i*12,29+i*12):
                    data[48*y+5:48*y+23+i]=bytes([110+i*15])*(18+i)
                path.write_bytes(b'P5\n48 64\n255\n'+data)
            for dpi,media,extra in [('360','Plain',[]),('720','Matte',['--borderless'])]:
                cmd=[RENDERER,'--paper','Custom','--width-mm','60','--height-mm','90',
                     '--dpi',dpi,'--media',media,'--source','Rear',*extra]
                singles=[subprocess.check_output([*cmd,f]) for f in files]
                targets=[f.with_suffix('.escp2') for f in files]
                entries=[]
                for target,raw in zip(targets,singles):
                    target.write_bytes(raw)
                    parsed=audit(raw,expected_dpi=int(dpi),expected_media=media.lower())
                    self.assertEqual(parsed,audit(raw,observe=lambda *_:None))
                    entries.append({'audit':parsed})
                pages=ReviewedPages(entries,targets,lambda data,e:audit(data),cache_limit=0)
                order=[1,1,0,0]
                sheets=plan(entries,order)
                self.assertEqual(describe(sheets)['jobs'],1)
                wire=b''.join(pages.payload(s) for s in sheets)
                native=subprocess.check_output([*cmd,'--job-mode',*(files[n] for n in order)])
                self.assertEqual(len(wire),len(native))
                self.assertTrue(wire==native)
                for kwargs in ({'mode':'separate'},{'feeder':'rear-slot'}):
                    separate=plan(entries,order,**kwargs)
                    self.assertEqual(describe(separate)['jobs'],4)
                    self.assertTrue(b''.join(pages.payload(s) for s in separate)==
                                    b''.join(singles[n] for n in order))
                targets[0].write_bytes(b'stale')
                with self.assertRaisesRegex(ValueError,'changed'):
                    pages.payload(sheets[-1])

    def test_unknown_framing_and_alternating_settings(self):
        def page(setup):
            frame=dict(setup=setup,trailer='z',start=1,end=9) if setup else None
            return dict(audit=dict(framing=frame,bytes=10))
        entries=[page('a'),page('b'),page(None)]
        self.assertEqual(describe(plan(entries,[0,1,1,0,0,2,2]))['starts'],[1,2,4,6,7])
        self.assertIsNone(audit(stream())['framing'])

    def test_fast_and_reference_decoders(self):
        rng=random.Random(53)
        for _ in range(120):
            packed=bytearray()
            width=0
            for j in range(10):
                if rng.randrange(3)==0: packed.append(128)
                code=rng.choice([0,1,127,129,130,255,rng.randrange(128)])
                width+=code+1 if code<128 else 257-code
                packed.append(code)
                packed.extend(rng.randbytes(code+1) if code<128 else bytes([rng.choice([0,1,235])]))
            data=stream(compression=1,width=width,payload=packed)
            with patch('audit_escp2._count',None):
                expected=audit(data)
            self.assertEqual(audit(data),expected)
            with self.assertRaises(ValueError): audit(data[:-3])
            with self.assertRaises(ValueError): audit(stream(compression=1,width=width-1,payload=packed))
