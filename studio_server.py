# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local, session-scoped interface to the existing pigment renderer."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pymupdf as fitz
from PIL import Image
from io import BytesIO

import print_black_cli as engine
from printer_config import validate_endpoint
from print_layout import MM, selected_box

ROOT = Path(__file__).resolve().parent
JOBS = ROOT / 'output/jobs'
PRESETS = ROOT / 'output/studio-presets.json'
PRINTER_CONFIG = ROOT / 'output/printer.json'
PDF_LOCK = threading.Lock()  # PyMuPDF documents must not be used concurrently.
TOKEN = secrets.token_urlsafe(32)
LIMIT = 512 * 1024 * 1024
OPTIONS = set('pages paper box dpi media feeder direction quality black-point dither position offset-x offset-y rotate x-correction y-correction ink tone threshold gamma contrast brightness copies subset batch'.split())
FLAGS = set('collate reverse marks borderless white-margins calibration edge-test test-chart'.split())


def arguments(settings):
    # Only allow print settings. Bind every value directly to its option so
    # that uploaded filenames or text cannot inject transport or path flags.
    result = []
    for name, value in settings.items():
        if name in FLAGS and type(value) is bool:
            if value:
                result.append('--' + name)
            elif name in ('collate', 'white-margins', 'borderless'):
                result.append('--no-' + name)
        elif name in OPTIONS and type(value) in (str, int, float) and len(str(value)) <= 8192:
            result.append('--' + ('max-ink' if name == 'ink' else name) + '=' + str(value))
        else:
            raise ValueError('Invalid print option ' + name)
    return result


def info(path):
    with PDF_LOCK, fitz.open(path, filetype='pdf') as doc:
        if doc.needs_pass or not doc.is_pdf or not len(doc):
            raise ValueError('Choose an unlocked PDF with at least one page.')
        return dict(id=path.parent.name, name=path.name, count=len(doc))


def snapshot(folder, name, data):
    name = Path(name).name
    if not name.lower().endswith('.pdf') or not data or len(data)>LIMIT:
        raise ValueError('Choose a PDF up to 512 MB.')
    path = folder / secrets.token_hex(10) / name
    path.parent.mkdir()
    path.write_bytes(data)
    return path, info(path)


def preview(path, page, box, size):
    with PDF_LOCK, fitz.open(path) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError('Page outside PDF')
        pg = doc[page-1]
        rect = selected_box(doc, pg, box)
        factor = size/max(rect.width,rect.height)
        pix = pg.get_pixmap(matrix=fitz.Matrix(factor,factor),clip=rect,
                            colorspace=fitz.csGRAY,alpha=False)
        im = Image.frombytes('L',(pix.width,pix.height),pix.samples)
    stream = BytesIO()
    im.save(stream,format='PNG')
    return stream.getvalue(), [rect.width/MM,rect.height/MM]


def summary(report, folder):
    ctrl = report['controls']
    chart = next((k for k in ('edge_test','test_chart','calibration') if ctrl.get(k)),None)
    title = {'edge_test':'Edge uniformity','test_chart':'Ink density','calibration':'Size calibration'}.get(chart)
    return dict(id=folder.name, name=title or Path(report['source']).name,
                date=folder.stat().st_mtime*1000, status=report['status'],
                sent=report['sent_pages'], sheets=len(report['sequence_entry_indices']),
                batch=report.get('batch'), seconds=report.get('preparation_seconds'),
                paper=report['paper'], feeder=report['feeder_requested'],
                controls=ctrl, pages=[dict(number=e['original_page'], mode=e.get('border_mode',''),
                     size=e['printed_size_mm'], origin=e['placement_mm'], zones=e.get('borderless_quality_zones_touched',[]),
                     channels=list(e.get('audit',{}).get('raster_packets_by_channel',{})),
                     preview=Path(e.get('stream','')).stem) for e in report['pages']])


def read_history():
    jobs=[]
    for folder in sorted(JOBS.glob('*/job.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:100]:
        try:
            jobs.append(summary(json.loads(folder.read_text()),folder.parent))
        except (ValueError,KeyError,TypeError,OSError):
            continue
    return jobs


def presets():
    return json.loads(PRESETS.read_text()) if PRESETS.exists() else {}


class Studio:
    def __init__(self,folder):
        self.folder=folder
        self.docs={}
        self.lock=threading.RLock()
        self.process=None
        self.state=dict(stage='idle')
        self.review=None
        self.default=None
        self.host, self.port = '', 9100
        if PRINTER_CONFIG.is_file():
            try:
                config = json.loads(PRINTER_CONFIG.read_text())
                self.host, self.port = validate_endpoint(config['host'], config['port'])
            except (OSError, ValueError, KeyError, TypeError):
                pass
        elif engine.parser().parse_args([]).host:
            self.host, self.port = validate_endpoint(engine.parser().parse_args([]).host, 9100)
        path=Path(engine.DEFAULT_PDF)
        if engine.DEFAULT_PDF and path.is_file() and path.stat().st_size<=LIMIT:
            try:
                self.default=self.add(path.name,path.read_bytes())
            except Exception:
                pass

    def add(self,name,data):
        path,meta=snapshot(self.folder,name,data)
        self.docs[meta['id']]=path
        return meta

    def printer(self):
        return dict(host=self.host, port=self.port)

    def configure_printer(self, body):
        host, port = validate_endpoint(body.get('host'), body.get('port'), required=True)
        with self.lock:
            if self.state['stage'] in ('preparing', 'sending'):
                raise ValueError('Wait until the current job finishes.')
            PRINTER_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            temp = PRINTER_CONFIG.with_suffix('.' + secrets.token_hex(6) + '.tmp')
            temp.write_text(json.dumps(dict(host=host, port=port), indent=2))
            temp.replace(PRINTER_CONFIG)
            self.host, self.port = host, port
            # The previously reviewed destination has changed.
            self.review = None
            self.state = dict(stage='idle')
            return self.printer()

    def prepare(self,body):
        settings=body['settings']
        opts=arguments(settings)
        if not any(settings.get(k) for k in ('edge-test','calibration','test-chart')):
            opts.append('--file='+str(self.docs[body['document']]))
        job=JOBS / ('studio-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        with self.lock:
            if self.state['stage'] in ('preparing','sending'):
                raise ValueError('A job is already running.')
            self.review=None
            opts.extend(['--host='+self.host, '--port='+str(self.port)])
            proc=subprocess.Popen([sys.executable,'-u',str(ROOT/'print_black_cli.py'),
                                  '--output-dir='+str(job),*opts], cwd=ROOT,
                                  start_new_session=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,text=True)
            self.process=proc
            self.state=dict(stage='preparing',done=0,message='Checking artwork and margins…')
            threading.Thread(target=self.collect,args=(job,proc),daemon=True).start()
            return self.state.copy()

    def collect(self,job,proc):
        last=''
        try:
            with proc.stdout:
                for line in proc.stdout:
                    last=line.strip() or last
                    with self.lock:
                        if self.process is not proc: continue
                        if line.startswith('Paper:'):
                            self.state['message']='Rendering pigment black…'
                        if line.startswith('Audited page'):
                            self.state['done']+=1
            if proc.wait():
                raise ValueError(last.split('error: ')[-1].removeprefix('Error: ') or 'Unable to prepare the job.')
            report=json.loads((job/'job.json').read_text())
            if report['status']!='prepared' or report['sent_pages']:
                raise ValueError('Unexpected print status')
            with self.lock:
                if self.process is not proc: return
                review=summary(report,job)
                self.review=(job,report)
                self.state=dict(stage='review',job=review)
                self.process=None
        except Exception as error:
            with self.lock:
                if self.process is proc:
                    self.process=None
                    self.state=dict(stage='error',message=str(error))

    def cancel(self):
        with self.lock:
            if self.state['stage']=='sending':
                raise ValueError('Cancel a transmitted job on the printer.')
            proc=self.process
            if proc and proc.poll() is None:
                try: os.killpg(proc.pid,signal.SIGTERM)
                except ProcessLookupError: pass
            self.process=None
            self.review=None
            self.state=dict(stage='idle')
            return self.state

    def send(self,body):
        with self.lock:
            if not self.review or self.state['stage']!='review' or self.review[0].name!=body.get('confirm'):
                raise ValueError('Review a fresh job before printing.')
            job,report=self.review
            validate_endpoint(report['controls']['host'], report['controls']['port'], required=True)
            self.review=None
            self.state=dict(stage='sending',job=summary(report,job))
            threading.Thread(target=self.transfer,args=(job,report),daemon=False).start()
            return self.state

    def transfer(self,job,report):
        try:
            targets=[Path(e['stream']) for e in report['pages']]
            engine.transmit(report,job/'job.json',targets,argparse.Namespace(**report['controls']))
            self.state=dict(stage='sent',job=summary(report,job))
        except Exception as error:
            self.state=dict(stage='error',message=str(error))

    def post(self,route,body):
        if route=='printer': return self.configure_printer(body)
        if route=='preset':
            name=body['name'].strip()
            if not 0<len(name)<=60:
                raise ValueError('Choose a name of up to 60 characters.')
            with self.lock:
                records=presets()
                if 'settings' in body:
                    arguments(body['settings'])
                    if name in records: raise ValueError('That preset name already exists.')
                    records[name]=body['settings']
                else:
                    records.pop(name,None)
                temp=PRESETS.with_suffix('.'+secrets.token_hex(6)+'.tmp')
                temp.write_text(json.dumps(records,indent=2))
                temp.replace(PRESETS)
                return records
        if route=='prepare': return self.prepare(body)
        if route=='cancel': return self.cancel()
        if route=='send': return self.send(body)
        if route=='reveal':
            folder=job_folder(body['id'])
            subprocess.run(['/usr/bin/open',str(folder)],check=True)
            return {}
        raise ValueError('Unknown request')


def job_folder(name):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',name): raise ValueError('Invalid job')
    folder=JOBS/name
    if folder.is_symlink() or not (folder/'job.json').is_file(): raise ValueError('Job unavailable')
    return folder


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass

    def respond(self,body,mime='application/json',status=200,headers=None):
        if not isinstance(body,bytes):
            body=json.dumps(body,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        for k,v in (headers or {}).items(): self.send_header(k,str(v))
        self.end_headers()
        self.wfile.write(body)

    def handle_route(self):
        app=self.server.app
        prefix='/'+TOKEN+'/'
        if self.headers.get('Host')!=self.server.host or not self.path.startswith(prefix):
            return self.respond({},status=403)
        route=self.path[len(prefix):].split('?')[0]
        if self.command=='POST':
            if self.headers.get('Origin')!='http://'+self.server.host or self.headers.get('X-Studio')!='1':
                return self.respond({},status=403)
            length=int(self.headers['Content-Length'])
            if not 0<length<=(LIMIT if route=='upload' else 65536): raise ValueError('File or request too large')
            data=self.rfile.read(length)
            if route=='upload': return self.respond(app.add(unquote(self.headers['X-Name']),data))
            return self.respond(app.post(route,json.loads(data)))
        if route in ('','studio.js','studio.css','logo.svg'):
            mime={'':'text/html; charset=utf-8','studio.js':'text/javascript','studio.css':'text/css','logo.svg':'image/svg+xml'}
            return self.respond((ROOT/'studio'/(route or 'index.html')).read_bytes(),mime[route])
        if route=='start': return self.respond(dict(document=app.default,host=app.host,port=app.port,state=app.state))
        if route=='state': return self.respond(app.state)
        if route=='history': return self.respond(read_history())
        if route=='presets': return self.respond(presets())
        if route.startswith('pdf/'):
            _,key,page,box,kind=route.split('/')
            data,dimensions=preview(app.docs[key],int(page),box,{'thumb':240,'view':1800,'detail':3400}[kind])
            return self.respond(data,'image/png',headers={'X-Size':json.dumps(dimensions),'Cache-Control':'private, max-age=1800'})
        if route.startswith('proof/'):
            _,name,stem=route.split('/')
            folder=job_folder(name)
            if not re.fullmatch(r'page-(?:chart|[0-9]+)',stem): raise ValueError('Unknown page')
            path=folder/(stem+'.png')
            if path.is_symlink(): raise ValueError('Unknown page')
            return self.respond(path.read_bytes(),'image/png')
        self.respond({},status=404)

    def do_GET(self):
        try: self.handle_route()
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as exc:
            self.respond(dict(error=str(exc) or 'Check PDF and settings.'),status=400)
    do_POST=do_GET


def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='pigment-studio-') as tmp, ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.app=Studio(Path(tmp))
        server.host='127.0.0.1:'+str(server.server_port)
        url=f'http://{server.host}/{TOKEN}/'
        print(url,flush=True)
        if '--app' in sys.argv:
            def watch():
                sys.stdin.read()
                if server.app.state['stage']!='sending': server.app.cancel()
                server.shutdown()
            threading.Thread(target=watch,daemon=True).start()
        elif '--no-browser' not in sys.argv:
            webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally:
            if server.app.state['stage']!='sending': server.app.cancel()


if __name__=='__main__': main()
