"""Click-only update and research actions for the Windows workbench. No listener or timer."""
from __future__ import annotations
import base64, hashlib, json, os, re, secrets, sys, time, unicodedata
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
LINK = DATA / 'workbench-link.js'
SCHEME = 'radar-desk-' + hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()[:12]
CLASSES = 'Software\\Classes\\' + SCHEME
OWNER = str(Path(__file__).resolve())
ASSIGN = 'window.radarButton='
ID = re.compile(r'[0-9a-f]{32}')
PROGRESS = ('sources','market','score','summary','publish')
RESEARCH_PROGRESS = ('plan','search','rank','fetch','read','verify','analyze','write','explain')
RESEARCH_URI = re.compile(re.escape(SCHEME)+r'://research/([a-f0-9]{32})/([a-f0-9]{32})/([A-Za-z0-9_-]{1,1536})')
RESEARCH_ASSIGN = 'window.radarResearch='

def atomic_js(path, prop, value):
    # Constant assignment target, strict JSON, no raw markup or non-ASCII line separators.
    path.parent.mkdir(exist_ok=True,parents=True)
    text = prop + json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c') + ';'
    tmp = path.with_suffix('.'+str(os.getpid())+'.tmp')
    try:
        tmp.write_text(text,encoding='utf-8')
        for n in range(6):
            try:
                os.replace(tmp,path)
                return
            except PermissionError:
                if n==5:raise
                time.sleep(.04)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise

def current_ticket():
    try:
        js = LINK.read_text('utf8')
        if not js.startswith(ASSIGN) or not js.endswith(';'):return None
        data = json.loads(js[len(ASSIGN):-1])
        if (isinstance(data,dict) and data.get('scheme')==SCHEME
                and isinstance(data.get('ticket'),str) and ID.fullmatch(data['ticket'])):
            return data['ticket']
    except (OSError,ValueError):
        pass
    return None

def validate(uri):
    # Never pass a URL, path, shell expression or option from the caller to the collector.
    match = re.fullmatch(re.escape(SCHEME)+r'://refresh/([a-f0-9]{32})/([a-f0-9]{32})',uri)
    ticket = current_ticket() if match else None
    if match and ticket and secrets.compare_digest(ticket,match[1]):return match[2]
    return None

def _unique_fields(pairs):
    fields=dict(pairs)
    if len(fields)!=len(pairs):raise ValueError('duplicate field')
    return fields

def validate_research(uri):
    """Decode a bounded, canonical UTF-8 JSON envelope. Its fields never become CLI options."""
    match=RESEARCH_URI.fullmatch(uri)
    ticket=current_ticket() if match else None
    if not ticket or not secrets.compare_digest(ticket,match[1]):return None
    encoded=match[3].encode('ascii')
    try:
        raw=base64.b64decode(encoded+b'='*(-len(encoded)%4),altchars=b'-_',validate=True)
        if base64.urlsafe_b64encode(raw).rstrip(b'=')!=encoded:return None
        data=json.loads(raw.decode('utf8'),object_pairs_hook=_unique_fields)
    except (ValueError,RecursionError):
        return None
    if not isinstance(data,dict) or set(data)-{'rounds'}!={'q','days','mode'}:return None
    rounds=data.get('rounds',1)
    if type(rounds) is not int or rounds not in (1,2):return None
    q,days,mode=data['q'],data['days'],data['mode']
    if type(days) is not int or days not in (7,30,90,365) or mode not in ('web','local'):return None
    if not isinstance(q,str) or not 1<=len(q)<=180 or not q.strip():return None
    if any(unicodedata.category(c) in ('Cc','Cf','Cs','Zl','Zp') for c in q):return None
    return (match[2],q.strip(),days,mode)+((2,) if rounds==2 else ())

def validate_qa(uri):
    match=re.fullmatch(re.escape(SCHEME)+r'://(ask|setup|models|sources)/([a-f0-9]{32})/([a-f0-9]{32})/([a-f0-9]{64})',uri)
    ticket=current_ticket() if match else None
    if not ticket or not secrets.compare_digest(ticket,match[2]):return None
    return match[1],match[3],match[4]

def settings_action(action,payload):
    import radar
    if not isinstance(payload,dict):return {'problem':'请求格式错误。'}
    with radar.single_writer() as acquired:
        if not acquired:return {'problem':'正在更新或研究，请完成后再操作。'}
        try:
            if action=='sources':
                import sourcecenter
                return dict(result=sourcecenter.handle(payload))
            if action=='models':
                import modelcenter
                return dict(result=modelcenter.handle(payload))
        except ValueError as exc:
            return {'problem':str(exc)[:180]}
    return {'problem':'无法识别的操作。'}

def qa_once(action,job,capability):
    settings=action in ('sources','models')
    def write(status):
        if settings:atomic_js(DATA/'settings-progress.js','window.radarSettings=',status)
        else:atomic_js(DATA/'qa-progress.js','window.radarQA=',status)
    try:
        import deepseek_qa
        if settings:
            def ready(port):write(dict(job=job,stage='ready',port=port))
            deepseek_qa.serve(capability,ready,None,responder=lambda payload,_:settings_action(action,payload),
                              route='/'+action,limit=1024*1024)
            write(dict(job=job,stage='closed'))
            return 0
        deepseek_qa.launch(action,job,capability,write)
        return 0
    except Exception:
        write(dict(stage='error',job=job))
        return 1

def command():
    exe = Path(sys.executable).with_name('pythonw.exe')
    if not exe.is_file():raise RuntimeError('缺少 Python 的 pythonw.exe')
    return f'"{exe}" -I -B -X utf8 "{OWNER}" --from-page "%1"'

def registry_owner():
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,CLASSES) as key:
            try:return reg.QueryValueEx(key,'RadarOwner')[0]
            except FileNotFoundError:return ''
    except FileNotFoundError:return None

def configure(remove=False):
    import winreg as reg
    owner = registry_owner()
    if owner is not None and owner!=OWNER:raise RuntimeError('同名入口属于其他应用，未更改。')
    paths = [CLASSES, CLASSES+'\\shell', CLASSES+'\\shell\\open', CLASSES+'\\shell\\open\\command']
    if remove:
        atomic_js(LINK,ASSIGN,None)
        if owner==OWNER:
            for path in reversed(paths):
                try:reg.DeleteKey(reg.HKEY_CURRENT_USER,path)
                except FileNotFoundError:pass
        print('已取消工作台按钮连接。离线阅读和原有资料不受影响。')
        return
    cmd = command()
    with reg.CreateKey(reg.HKEY_CURRENT_USER,CLASSES) as key:
        reg.SetValueEx(key,'RadarOwner',0,reg.REG_SZ,OWNER)
        reg.SetValueEx(key,'',0,reg.REG_SZ,'URL:信息雷达 · 手动更新')
        reg.SetValueEx(key,'URL Protocol',0,reg.REG_SZ,'')
    with reg.CreateKey(reg.HKEY_CURRENT_USER,paths[-1]) as key:
        reg.SetValueEx(key,'',0,reg.REG_SZ,cmd)
    for prefix,prop in (('manual','window.radarJob='),('research',RESEARCH_ASSIGN)):
        for name in ('progress','busy'):
            path=DATA/(prefix+'-'+name+'.js')
            if not path.exists():atomic_js(path,prop,None)
    atomic_js(LINK,ASSIGN,{'scheme':SCHEME,'ticket':current_ticket() or secrets.token_hex(16)})
    verify()

def verify():
    import winreg as reg
    if registry_owner()!=OWNER or not current_ticket():raise RuntimeError('尚未连接此工作台')
    with reg.OpenKey(reg.HKEY_CURRENT_USER,CLASSES+'\\shell\\open\\command') as key:
        if reg.QueryValueEx(key,'')[0]!=command():raise RuntimeError('应用路径已变更，请重新连接。')
    print('工作台按钮已连接当前用户。只在点击时运行一次。')

def _reporter(uid,prefix,prop):
    last=[None,0.0]
    def report(stage,done=0,total=0,**result):
        now=time.monotonic()
        if stage==last[0] and done!=total and now-last[1]<.25:return
        last[:]=[stage,now]
        filename=prefix+('-busy.js' if stage=='busy' else '-progress.js')
        atomic_js(DATA/filename,prop,dict(job=uid,stage=stage,done=done,
                  total=total,at=int(time.time()*1000),**result))
    return report

def collect_once(uid,radar):
    report=_reporter(uid,'manual','window.radarJob=')
    def progress(stage,done,total):
        if stage in PROGRESS:report(stage,int(done),int(total))
    try:
        with radar.single_writer() as acquired:
            if not acquired:
                report('busy')
                return 0
            report('starting')
            args=SimpleNamespace(build=False,snapshot=None,summarize=True,fragment=None)
            summary=radar.refresh(args,progress=progress)
            counts={k:int(summary[k]) for k in ('ok','total','covered','items','new')}
            report('done',**counts)
        return 0
    except Exception as error:
        report('error',reason='paused' if isinstance(error,RuntimeError) and '全部来源已暂停' in str(error)
               else 'network' if isinstance(error,RuntimeError) and '未获得可用条目' in str(error)
               else 'files' if isinstance(error,PermissionError) else 'failed')
        return 1

def research_once(radar,uid,question,days,mode,rounds=1):
    """Share the update lock and keep a single replaceable browser handoff."""
    report=_reporter(uid,'research',RESEARCH_ASSIGN)
    def progress(stage,done,total):
        if stage in RESEARCH_PROGRESS:report(stage,int(done),int(total))
    try:
        with radar.single_writer() as acquired:
            if not acquired:
                report('busy')
                return 0
            try:
                report('starting')
                import research
                result=research.run(question,days,mode,progress,**({'rounds':2} if rounds==2 else {}))
                if not isinstance(result,dict):raise ValueError('invalid result')
                report('done',report=result)
            except Exception as error:
                # Send the terminal state before releasing the lock, without the exception text.
                reason=('network' if isinstance(error,(ConnectionError,TimeoutError))
                        else 'files' if isinstance(error,(PermissionError,FileNotFoundError))
                        else 'failed')
                report('error',reason=reason)
                return 1
    except OSError:
        # A failed handoff must not leak a question or response on stderr.
        return 1
    return 0

def main(args):
    if len(args)==2 and args[0]=='--from-page':
        uid=validate(args[1])
        request=None if uid else validate_research(args[1])
        qa=None if uid or request else validate_qa(args[1])
        if not uid and not request and not qa:return 2
        os.chdir(ROOT)
        sys.path.insert(0,str(ROOT / 'src'))
        with open(os.devnull,'w',encoding='utf8') as log,redirect_stdout(log),redirect_stderr(log):
            if qa:return qa_once(*qa)
            import radar
            if request:return research_once(radar,*request)
            return collect_once(uid,radar)
    if args==['--install']:configure()
    elif args==['--remove']:configure(True)
    elif args==['--verify']:verify()
    else:return 2
    return 0

if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
