# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integration tests with temporary PDFs and a simulated printer socket."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import pymupdf
import studio_server as studio


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for key,filename in [('JOBS','jobs'),('PRESETS','presets.json'),('PRINTER_CONFIG','printer.json')]:
            mocked=patch.object(studio,key,self.root/filename)
            mocked.start()
            self.addCleanup(mocked.stop)
        with patch('studio_server.engine.DEFAULT_PDF',''), patch.dict('os.environ',{'PIGMENT_PRINTER_HOST':''}):
            self.app=studio.Studio(self.root)
        self.app.configure_printer({'host':'printer.example','port':9100})
        with pymupdf.open() as pdf:
            for i in range(2):
                page=pdf.new_page(width=288,height=432)
                page.draw_rect(pymupdf.Rect(40,60,112,132),fill=(0,),color=None)
                if i: page.draw_line((1,10),(1,30),color=(0,))
            self.doc=self.app.add('a & b.pdf',pdf.tobytes())
        self.body=dict(document=self.doc['id'],settings=dict(paper='4x6',dpi=360,pages='1,2',copies=2))
        connection=patch('print_black_cli.socket.create_connection')
        self.sock=connection.start()
        self.addCleanup(connection.stop)

    def wait(self):
        for _ in range(300):
            if self.app.state['stage'] not in ('preparing','sending'):
                return self.app.state
            time.sleep(.1)
        self.fail('Studio did not finish')

    def reviewed(self):
        self.app.prepare(self.body)
        state=self.wait()
        self.assertEqual(state['stage'],'review',state)
        self.sock.assert_not_called()
        return state['job']

    def test_confirmed_job_transmits_only_reviewed_bytes_once(self):
        job=self.reviewed()
        self.assertEqual(job['name'],'a & b.pdf')
        self.assertEqual([e['mode'] for e in job['pages']],['white_margins','borderless'])
        self.assertEqual(job['sheets'],4)
        with self.assertRaises(ValueError): self.app.send(dict(confirm='stale'))
        self.sock.assert_not_called()
        folder=studio.JOBS/job['id']
        data=[(folder/(p['preview']+'.escp2')).read_bytes() for p in job['pages']]
        self.app.send(dict(confirm=job['id']))
        with self.assertRaises(ValueError): self.app.send(dict(confirm=job['id']))
        self.assertEqual(self.wait()['stage'],'sent')
        sent=self.sock.return_value.__enter__.return_value.sendall.call_args_list
        self.assertEqual([x.args[0] for x in sent],data*2)
        self.assertEqual(studio.read_history()[0]['sent'],4)
        self.sock.assert_called_once_with(('printer.example',9100),timeout=15)

    def test_same_mode_uses_one_setup_for_every_copy(self):
        self.body['settings']['borderless']=True
        self.body['settings']['reverse']=True
        self.body['settings']['collate']=False
        job=self.reviewed()
        self.assertEqual(job['batch']['jobs'],1)
        self.assertEqual([e['number'] for e in job['pages']],[2,1])
        folder=studio.JOBS/job['id']
        originals=[(folder/(e['preview']+'.escp2')).read_bytes() for e in job['pages']]
        frames=[studio.engine.audit(raw)['framing'] for raw in originals]
        self.app.send(dict(confirm=job['id']))
        self.assertEqual(self.wait()['stage'],'sent')
        sent=self.sock.return_value.__enter__.return_value.sendall.call_args_list
        self.assertEqual(len(sent),4)
        for pos,call in enumerate(sent):
            i=pos//2
            start=0 if pos==0 else frames[i]['start']
            stop=len(originals[i]) if pos==3 else frames[i]['end']
            self.assertEqual(bytes(call.args[0]),originals[i][start:stop])
        self.sock.assert_called_once()
        self.assertEqual(studio.read_history()[0]['batch'],job['batch'])

    def test_network_failure_stops_without_retry(self):
        self.body['settings'].update(pages='1',copies=3)
        job=self.reviewed()
        self.assertEqual(job['batch']['jobs'],1)
        send=self.sock.return_value.__enter__.return_value.sendall
        send.side_effect=[None,OSError('interrupted')]
        self.app.send(dict(confirm=job['id']))
        self.assertEqual(self.wait()['stage'],'error')
        self.assertEqual(send.call_count,2)
        self.assertEqual(studio.read_history()[0]['sent'],1)
        with self.assertRaises(ValueError): self.app.send(dict(confirm=job['id']))
        self.sock.assert_called_once()

    def test_changed_bytes_stop_before_network(self):
        job=self.reviewed()
        (studio.JOBS/job['id']/'page-2.escp2').write_bytes(b'changed')
        self.app.send(dict(confirm=job['id']))
        self.assertEqual(self.wait()['stage'],'error')
        self.sock.assert_not_called()

    def test_upload_preview_and_presets(self):
        data,size=studio.preview(self.app.docs[self.doc['id']],1,'media',1800)
        self.assertTrue(data.startswith(b'\x89PNG'))
        self.assertAlmostEqual(size[0],101.6)
        self.app.post('preset',dict(name='Labels',settings={'media':'matte'}))
        self.assertEqual(studio.presets(),{'Labels':{'media':'matte'}})
        self.app.post('preset',dict(name='Labels'))
        self.assertEqual(studio.presets(),{})

    def test_no_user_controlled_transport_or_output(self):
        for key in ('print','send-to','output','output-dir','file','host','port','scale','fit'):
            with self.assertRaises(ValueError): studio.arguments({key:'X'})
        self.assertEqual(studio.arguments({'paper':'--print'}),['--paper=--print'])
        self.sock.assert_not_called()

    def test_printer_configuration_binds_review_to_destination(self):
        job=self.reviewed()
        self.assertEqual(job['controls']['host'],'printer.example')
        self.app.configure_printer({'host':'192.0.2.10','port':9101})
        with self.assertRaises(ValueError):
            self.app.send(dict(confirm=job['id']))
        self.sock.assert_not_called()
        self.assertEqual(studio.Studio(self.root).printer(),{'host':'192.0.2.10','port':9101})

    def test_invalid_printer_endpoint(self):
        for host,port in [('https://example.com',9100),('printer.example',0),('',9100)]:
            with self.assertRaises(ValueError):
                self.app.configure_printer({'host':host,'port':port})
        self.sock.assert_not_called()

    def test_cancel_never_sends(self):
        self.app.prepare(self.body)
        self.app.cancel()
        self.assertEqual(self.app.state['stage'],'idle')
        with self.assertRaises(ValueError): self.app.send(dict(confirm=''))
        self.sock.assert_not_called()


if __name__=='__main__': unittest.main()
