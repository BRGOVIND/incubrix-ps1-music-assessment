"""Local-only browser demo of the actual Compose API and test command."""

import json
import subprocess
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

BASE='http://127.0.0.1:8000'
PAGE="""<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Music Engine — Technical Demo</title><style>body{margin:0;background:#101729;color:#f4f7fb;font:18px Arial,sans-serif}main{max-width:980px;margin:40px auto;padding:24px}h1{font-size:38px}p{color:#b9cadd;line-height:1.5}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}.panel{background:#192b43;border-radius:17px;padding:24px}button{background:#79e8c2;border:0;border-radius:9px;padding:13px 16px;font-weight:700;cursor:pointer}pre{white-space:pre-wrap;background:#071225;padding:18px;border-radius:12px;color:#79e8c2;min-height:180px;overflow-wrap:anywhere}small{color:#91b4ca}a{color:#79e8c2}</style><main><small>CANDIDATE DEMONSTRATION · LOCAL DOCKER STACK · ORIGINAL SYNTHESIS</small><h1>Prompt → four real stems</h1><p>The normal and failure buttons call the running API. The test button runs the real Compose test suite. Four independent note parts share one beat/key plan; a shared mastering factor keeps their sum equal to the mix.</p><div class='grid'><section class='panel'><h2>Normal job</h2><p>Generate a 6-second instrumental with an exact-length WAV, four stems and a manifest.</p><button onclick="run('normal')">Run job</button></section><section class='panel'><h2>Failure path</h2><p>Send an invalid key, then inspect the structured failed-job response.</p><button onclick="run('failure')">Run failure</button></section><section class='panel'><h2>Tests</h2><p>Run unit, integration and S3-backed end-to-end tests in Docker.</p><button onclick="run('tests')">Run tests</button></section></div><h2>Live result</h2><pre id='result'>Ready. Select a check.</pre><p><a href='http://127.0.0.1:8000/docs'>OpenAPI docs</a> · <a href='http://127.0.0.1:8000/ready'>Readiness check</a></p><script>async function run(mode){let p=document.querySelector('#result');p.textContent='Running '+mode+'…';let r=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode})});let data=await r.json();p.textContent=JSON.stringify(data,null,2)}</script></main></html>"""


def call(method,path,payload=None,headers=None):
    body=json.dumps(payload).encode() if payload is not None else None
    request=Request(BASE+path,data=body,headers={'Content-Type':'application/json',**(headers or {})},method=method)
    with urlopen(request,timeout=30) as response:
        return json.load(response)


def job(mode):
    payload={'prompt':'Playful instrumental for a creator tutorial','duration_s':6,'seed':2026}
    if mode=='failure':payload['key']='Invalid key'
    created=call('POST','/api/v1/music/jobs',payload,{'Idempotency-Key':f'demo-{uuid.uuid4().hex}'})
    result=None
    for _ in range(200):
        result=call('GET',f'/api/v1/jobs/{created["job_id"]}')
        if result['status'] in ('succeeded','failed'):break
        time.sleep(.1)
    if mode=='normal' and result['status']=='succeeded':
        url=result['result_links']['music_manifest.json']
        with urlopen(url,timeout=30) as response:manifest=json.load(response)
        return {'status':result['status'],'job_id':result['job_id'],'duration_s':manifest['duration_s'],'stem_count':len(manifest['stems']),'lufs':manifest['mastering']['integrated_lufs'],'true_peak_dbtp':manifest['mastering']['true_peak_dbtp'],'render_seconds':manifest['render_seconds'],'mix_url':result['result_links']['mix.wav'],'manifest_url':url}
    return {'status':result['status'],'job_id':result['job_id'],'error':result['error']}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/':self.send_error(404);return
        data=PAGE.encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)

    def do_POST(self):
        if self.path!='/run':self.send_error(404);return
        try:
            request=json.loads(self.rfile.read(min(int(self.headers.get('Content-Length','0')),10000)))
            mode=request.get('mode')
            if mode in ('normal','failure'):
                response=job(mode)
            elif mode=='tests':
                proc=subprocess.run(['docker','compose','exec','-T','-e','E2E_URL=http://127.0.0.1:8000','api','python','-m','pytest','-q'],capture_output=True,text=True,timeout=150)
                response={'status':'passed' if proc.returncode==0 else 'failed','exit_code':proc.returncode,'output':proc.stdout[-2600:],'stderr':proc.stderr[-800:]}
            else:raise ValueError('Unknown demo action')
            status=200
        except Exception as exc:
            response={'status':'failed','error':str(exc)};status=500
        data=json.dumps(response,indent=2).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)


if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8766),Handler).serve_forever()
