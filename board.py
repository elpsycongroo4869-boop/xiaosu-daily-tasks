"""Until Morning · Windows / Python 3.11+ standard library."""
import public_view, studio, skills, quota_guard, organize, merge, pin_win, model_gear, project_docs, dispatch_status
import sys, os, time, secrets, json, threading, webbrowser, argparse, subprocess, hashlib
from datetime import datetime
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from actions import DATA, ROOM, ARCH, SEC, QUOTA, change, child, version, ensure
from ledger import snapshot
from member_hosts import HOST_FILE, QUOTA_SOURCES
from limits import Meter
from recovery import Queue,evidence,agy_limits

VERSION='0.5.21-open-source-preview'
BASE=Path(__file__).resolve().parent
CONFIG_NAME='config.json'

def _load_configured_root():
    env_root=os.environ.get('XIAOSU_BOARD_ROOT','').strip()
    if env_root:
        return Path(env_root).expanduser()
    candidates=[BASE/CONFIG_NAME]
    local_app=os.environ.get('LOCALAPPDATA','').strip()
    if local_app:
        candidates.append(Path(local_app)/'XiaosuTaskBoard'/CONFIG_NAME)
    for cfg in candidates:
        try:
            if cfg.is_file() and not cfg.is_symlink():
                data=json.loads(cfg.read_text('utf-8-sig'))
                val=str(data.get('shared_root') or '').strip() if isinstance(data,dict) else ''
                if val:
                    p=Path(val).expanduser()
                    return p if p.is_absolute() else (cfg.parent/p).resolve()
        except (OSError,ValueError,TypeError):
            pass
    return None

def locate():
    configured=_load_configured_root()
    if configured is not None:
        return configured
    if (BASE.parent/DATA).is_dir():
        return BASE.parent
    return BASE/'board_data'

def fingerprint(root):
    rows=[]
    ensure((root/DATA).is_dir(),
        '共享库尚未连接或初始化（'+str(root)+'）。请先运行 py -B -X utf8 init_board.py --root "<你的共享目录>" --save-config，或启动时传入 --root。')
    for area in (DATA,ROOM,ARCH,studio.AREA,DATA+'/04_已拍板',ROOM+'/02_接棒箱',public_view.DUTY,dispatch_status.AREA,*skills.WATCH_DIRS,quota_guard.AREA):
        folder=child(root,area)
        if not folder.is_dir(): continue
        with os.scandir(folder) as files:
            for f in files:
                if f.name.startswith('.') or not f.name.lower().endswith(('.md','.txt','.gdoc')): continue
                if f.is_symlink() or not f.is_file(): continue
                st=f.stat()
                rows.append((area,f.name,st.st_mtime_ns,st.st_size))
    for name in (SEC,QUOTA,HOST_FILE):
        p=child(root,name)
        if p.exists():
            st=p.stat()
            rows.append(('',name,st.st_mtime_ns,st.st_size))
    return sorted(rows)

class Store:
    def __init__(self,root):
        self.root=root.resolve()
        self.sig=None
        self.meters={'Codex': Meter(), 'Antigravity': Meter(agy_limits)}
        self.queue=Queue(self.root)
        self.pin=pin_win.WindowPinManager()
        self.lock=threading.Lock()
    def _cached_meters(self,doc):
        return {
            who: dict(meter.value or {}, source=QUOTA_SOURCES[host])
            for host, who in doc['host_members'].items()
            if (meter := self.meters.get(host)) is not None and meter.last is not None
        }
    def _live_meters(self,force=False,target=None):
        doc=self.read()
        out={}
        for host, who in doc['host_members'].items():
            if host not in self.meters or (target is not None and target!=who):
                continue
            out[who]=dict(self.meters[host].get(force) or {}, source=QUOTA_SOURCES[host])
        return out
    def read(self,force=False):
        sig=fingerprint(self.root)
        if force or self.sig!=sig:
            doc=snapshot(self.root)
            for t in doc['tasks']:
                t['version']=version(t)
            doc['folder']=str(self.root)
            rev_src=[sig,[(t['id'],t['version']) for t in doc['tasks']],len(doc['notes']),len(doc['issues'])]
            doc['revision']=hashlib.sha256(json.dumps(rev_src,ensure_ascii=False).encode()).hexdigest()[:20]
            self.doc=doc
            self.sig=sig
        return self.doc
    def post(self,b):
        if b.get('op') in ('agy','limits'):
            host='Antigravity' if b['op']=='agy' else 'Codex'
            with self.lock:
                who=self.read()['host_members'].get(host)
                if not who:
                    return {}
                meter=self.meters[host].get(b.get('force') is True)
                if not self.queue.entries():
                    studio.observe(self.root,who,meter)
                return dict(meter or {}, source=QUOTA_SOURCES[host], member=who)
        if b.get('op')=='signals':return dict(marks=evidence(self.root),grants=[g for _,g in self.queue.entries()])
        if b.get('op') in ('arm','disarm'):return self.queue.set(b)
        if b.get('op')=='pin':return self.pin.handle(b)
        if b.get('op')=='quota_eval':
            with self.lock:
                meters=self._live_meters(force=b.get('force') is True)
                doc=self.read(False)
                return quota_guard.view(self.root,doc,meters=meters)
        with self.lock:
            if b.get('op')=='dispatch_status':
                task=next((t for t in self.read()['tasks'] if t['file']==b.get('file') and t['id']==b.get('tid')),None)
                ensure(task,'任务原件已变化，请刷新白板')
                return dispatch_status.task_status(self.root,task)
            if b.get('op')=='check':
                doc=self.read(False)
                checked_at=datetime.now().isoformat(' ',timespec='seconds')
                if b.get('revision')==doc['revision']:
                    return dict(changed=False,revision=doc['revision'],checked_at=checked_at)
                return dict(changed=True,revision=doc['revision'],checked_at=checked_at,digest=public_view.digest(self.root,doc))
            if b.get('op')=='read':
                doc=self.read(b.get('force',False))
                checked_at=datetime.now().isoformat(' ',timespec='seconds')
                if b.get('revision')==doc['revision']:
                    return dict(unchanged=True,revision=doc['revision'],checked_at=checked_at)
                return public_view.project(self.root,doc,meters=self._cached_meters(doc))
            if b.get('op')=='version_history':
                import catalog
                return catalog.inspect(self.root,b.get('project'),history=True)
            if b.get('op')=='project_doc':
                action=b.get('action')
                if action in ('index','read','compare','source','source_folder'):
                    doc=self.read()
                    rows=studio.entries(self.root,headers_only=True,kinds={'项目','归属','交付'})
                    pid=b.get('project_id','')
                    if action=='index':return project_docs.index(self.root,doc,rows,pid,b.get('tid',''))
                    if action=='read':return project_docs.read(self.root,doc,rows,pid,b.get('id',''))
                    if action=='compare':return project_docs.compare(self.root,doc,rows,pid,b.get('id',''))
                    item=project_docs.read_source(self.root,doc,rows,pid,b.get('source',''))
                    if action=='source_folder':
                        os.startfile(str(child(self.root,item['source']).parent))
                        return {}
                    return item
                res=project_docs.edit(self.root,b,'主人')
                self.sig=None
                return res
            if b.get('op')=='studio':
                result=studio.save(self.root,b)
                self.sig=None
                return dict(message=result)
            if b.get('op')=='organize':
                res=organize.handle(self.root,b,who='主人')
                self.sig=None
                return res
            if b.get('op')=='merge':
                res=merge.handle(self.root,b,who='主人')
                if b.get('action')!='plan':self.sig=None
                return res
            if b.get('op')=='gear':
                res=model_gear.handle(self.root,b,who='主人')
                self.sig=None
                return res
            if b.get('op')=='skills':
                result=skills.save(self.root,b)
                self.sig=None
                return dict(message=result)
            if b.get('op')=='quota_guard':
                result=quota_guard.save_policy(self.root,b)
                self.sig=None
                return dict(message=result)
            if b.get('op')=='skills_onboarding':
                return skills.onboarding_plan(self.root,b.get('who',''),b.get('role',''))
            if b.get('op')=='folder':
                area=b.get('area','')
                ensure(area in ('',DATA,ROOM,ARCH,studio.AREA,skills.AREA,quota_guard.AREA))
                p=child(self.root,area)
                ensure(p.is_dir(),'尚未创建此目录')
                os.startfile(str(p))
                return {}
            if b.get('op')=='decision':
                result=public_view.confirm(self.root,b)['message']
            else:
                target_owner=b.get('owner','')
                meters=self._live_meters(force=False,target=target_owner) if b.get('op') in ('new','update') and target_owner else None
                result=change(self.root,b,meters=meters)
            self.sig=None
            return dict(message=result)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,code,typ,data):
        if isinstance(data,str): data=data.encode()
        self.send_response(code)
        self.send_header('Content-Type',typ+'; charset=utf-8')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('Host')!=self.server.host: return self.send_error(403)
        if self.path=='/':
            html=(BASE/'index.html').read_text('utf-8').replace('__TOKEN__',self.server.token).replace('__WIN_TAG__',self.server.store.pin.win_tag)
            return self.send(200,'text/html',html)
        mime={'/project_docs.js':'text/javascript','/versions.js':'text/javascript','/rights.js':'text/javascript','/organize.js':'text/javascript','/organize.css':'text/css','/merge.js':'text/javascript','/merge.css':'text/css','/pin.js':'text/javascript','/pin.css':'text/css','/gear.js':'text/javascript','/gear.css':'text/css','/quick.js':'text/javascript','/icons.js':'text/javascript','/skills.js':'text/javascript','/quota.js':'text/javascript','/ux.js':'text/javascript','/app.js':'text/javascript','/style.css':'text/css','/moon.svg':'image/svg+xml'}
        if self.path in mime:
            return self.send(200,mime[self.path],(BASE/self.path[1:]).read_bytes())
        self.send_error(404)
    def do_POST(self):
        s=self.server
        if (self.path!='/board' or self.headers.get('Host')!=s.host or self.headers.get('Origin')!='http://'+s.host
                or self.headers.get('X-Session')!=s.token): return self.send_error(403)
        s.pulse=time.monotonic()
        status=200
        try:
            size=int(self.headers.get('Content-Length','0'))
            ensure(0<size<65536)
            b=json.loads(self.rfile.read(size))
            ensure(isinstance(b,dict))
            result=s.store.post(b)
        except (OSError,ValueError,KeyError,TypeError) as e:
            result={'error':str(e)}
            status=409
        except Exception as e:
            result={'error':'读取失败，请稍后重试。'+str(e)}
            status=500
        self.send(status,'application/json',json.dumps(result,ensure_ascii=False))

def server(root):
    s=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    s.host='127.0.0.1:'+str(s.server_port)
    s.store=Store(root)
    threading.Thread(target=s.store.queue.loop,daemon=True).start()
    s.token=secrets.token_urlsafe(32)
    s.pulse=time.monotonic()
    return s

def launch():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=locate())
    p.add_argument('--serve',action='store_true')
    p.add_argument('--version',action='store_true')
    a=p.parse_args()
    if a.version:
        print(VERSION)
        return
    ensure((a.root/DATA).is_dir(),
        '共享库尚未连接或初始化（'+str(a.root)+'）。请先运行 py -B -X utf8 init_board.py --root "<你的共享目录>" --save-config，或启动时传入 --root。')
    with server(a.root) as s:
        url='http://'+s.host+'/'
        if a.serve:
            print(url,flush=True)
            return s.serve_forever()
        app_profile=Path(os.environ.get('LOCALAPPDATA',str(BASE)))/'XiaosuBoardApp'/'profile'
        app_profile.mkdir(parents=True,exist_ok=True)
        for exe in (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',r'C:\Program Files\Google\Chrome\Application\chrome.exe'):
            if Path(exe).is_file():
                proc=subprocess.Popen([exe,'--app='+url,'--user-data-dir='+str(app_profile),'--window-size=1420,945','--no-first-run','--no-default-browser-check'])
                s.store.pin.register_launched(proc.pid,Path(exe).name)
                break
        else:
            webbrowser.open(url)
        s.timeout=3
        try:
            while time.monotonic()-s.pulse<240 or s.store.queue.entries():
                s.handle_request()
        finally:
            s.store.pin.release()
if __name__=='__main__':
    try: launch()
    except Exception as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0,str(e),'小苏的每日任务',16)
        raise

