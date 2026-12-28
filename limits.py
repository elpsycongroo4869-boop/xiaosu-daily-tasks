"""Read only the signed-in local Codex CLI's account-level usage windows."""
import json, os, subprocess, pathlib, threading, time

def _executable():
    folder=pathlib.Path(os.getenv('LOCALAPPDATA',''))/'OpenAI'/'Codex'/'bin'
    matches=sorted(folder.glob('*/codex.exe'),key=lambda p:p.stat().st_mtime,reverse=True)
    if matches:return str(matches[0])
    raise OSError('未找到桌面版 Codex')

def _window(w):
    if not w or not isinstance(w.get('usedPercent'),(int,float)):return None
    return dict(remaining=round(max(0,min(100,100-w['usedPercent'])),1),minutes=w.get('windowDurationMins'),reset=w.get('resetsAt'))

def extract(d):
    raw=(d.get('rateLimitsByLimitId') or {}).get('codex') or d.get('rateLimits') or {}
    if raw.get('limitId') not in (None,'codex'):return {}
    windows=[v for k in ('primary','secondary') if (v:=_window(raw.get(k)))]
    if not windows:return {}
    return dict(windows=windows,readAt=int(time.time()))

def read_limits():
    exe=_executable()
    proc=subprocess.Popen([exe,'app-server','--listen','stdio://'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,cwd=os.environ['LOCALAPPDATA'],creationflags=subprocess.CREATE_NO_WINDOW,
        text=True,encoding='utf8',errors='replace')
    def send(method,params,ident=None):
        obj=dict(method=method,params=params)
        if ident:obj['id']=ident
        proc.stdin.write(json.dumps(obj)+'\n')
        proc.stdin.flush()
    watch=threading.Timer(13,proc.kill)
    watch.daemon=True
    watch.start()
    try:
        send('initialize',dict(clientInfo=dict(name='morning_board',version='0.2',title='Morning Board')),1)
        for line in proc.stdout:
            msg=json.loads(line)
            if msg.get('id')==1:
                if 'error' in msg:break
                send('initialized',{})
                send('account/rateLimits/read',{},2)
            elif msg.get('id')==2:
                return extract(msg.get('result') or {})
        return {}
    finally:
        watch.cancel()
        try:proc.stdin.close()
        except OSError:pass
        try:proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()

class Meter:
    def __init__(self,probe=read_limits):
        self.probe=probe
        self.lock=threading.Lock()
        self.last=None
        self.value={}
    def get(self,force=False):
        with self.lock:
            if self.last is None or time.monotonic()-self.last>=(30 if force else 300):
                try:self.value=self.probe()
                except (OSError,ValueError,RuntimeError):self.value={}
                self.last=time.monotonic()
            return self.value

