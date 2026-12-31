"""Local per-task choices. The web page can only select fixed services or discovered GGUFs."""
from __future__ import annotations
import json,os,re,shutil,hashlib,secrets
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/'data'/'model-settings.json'
DEFAULTS=dict(qa='deepseek-flash',summary='auto',research='auto',scoring='minilm')
FIXED=dict(qa=('deepseek-flash','deepseek-v4-pro'),scoring=('minilm','rules'))
LOCAL={'summary','research'}

def valid(profile):
    if not isinstance(profile,dict) or set(profile)!=set(DEFAULTS):return False
    if any(not isinstance(x,str) for x in profile.values()):return False
    return all(profile[k] in options for k,options in FIXED.items()) and all(
        profile[k] in ('auto','off') or re.fullmatch(r'gguf-[a-f0-9]{24}',profile[k]) for k in LOCAL)

def load():
    try:
        profile=json.loads(FILE.read_text(encoding='utf8'))
        if valid(profile):return profile
    except (ValueError,OSError):pass
    return DEFAULTS.copy()

def engine():
    if os.environ.get('RADAR_LLAMA_SERVER'):
        return Path(os.environ['RADAR_LLAMA_SERVER']).expanduser()
    ollama=shutil.which('ollama')
    roots=[Path(ollama).parent] if ollama else []
    if os.environ.get('LOCALAPPDATA'):
        roots.append(Path(os.environ['LOCALAPPDATA'])/'Programs/Ollama')
    for root in roots:
        candidate=root/'lib/ollama/llama-server.exe'
        if candidate.is_file():return candidate
    return Path(shutil.which('llama-server') or ROOT/'.engine'/'llama-server.exe')

def available():
    result={}
    def add(path,label,default=False):
        try:
            if not path.is_file():return
            with path.open('rb') as f:
                if f.read(4)!=b'GGUF':return
            stat=path.stat()
            fingerprint=f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}'
            ident='gguf-'+hashlib.sha256(fingerprint.encode()).hexdigest()[:24]
            result[ident]=(path,label[:100])
            if default:result['auto']=result[ident]
        except OSError:pass
    manual=os.environ.get('RADAR_GGUF','')
    if manual:add(Path(manual),'环境变量指定的 GGUF',True)
    for path in sorted((ROOT/'.engine/gguf').glob('*.gguf'))[:100]:
        if not path.is_symlink():
            packaged=path.name=='qwen3.5-2b.gguf'
            add(path,'qwen3.5:2b' if packaged else path.name,packaged and not manual)
    home=Path(os.environ.get('OLLAMA_MODELS',str(Path.home()/'.ollama/models')))
    base=home/'manifests/registry.ollama.ai/library'
    for manifest in sorted(base.glob('*/*'))[:300]:
        try:
            if not manifest.is_file() or manifest.stat().st_size>1024*1024:continue
            data=json.loads(manifest.read_text(encoding='utf8'))
            label=manifest.parent.name+':'+manifest.name
            for layer in data['layers']:
                if layer.get('mediaType')!='application/vnd.ollama.image.model':continue
                digest=layer.get('digest','')
                if not re.fullmatch(r'sha256:[0-9a-f]{64}',digest):continue
                add(home/'blobs'/digest.replace(':','-'),label,label=='qwen3.5:2b' and not manual)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):pass
    return result

def selected(task):
    choice=load()[task]
    if choice=='off':raise FileNotFoundError('已关闭本地生成')
    pair=available().get(choice)
    if not pair or not pair[0].is_file():raise FileNotFoundError('所选本机模型未安装或已更换')
    return pair

def inspect():
    import deepseek_qa
    options=available()
    auto=options.get('auto')
    return dict(profile=load(),hasKey=bool(deepseek_qa.token()),engine=engine().is_file(),
                minilm=all((ROOT/'.engine'/name).is_file() for name in ('model_quint8_avx2.onnx','tokenizer.json')),
                auto=auto[1] if auto else '',choices=[dict(id=k,name=v[1]) for k,v in options.items() if k!='auto'])

def handle(data):
    if data=={'op':'inspect'}:return inspect()
    if set(data)!= {'op','profile'} or data['op']!='save' or not valid(data['profile']):raise ValueError('模型设置格式无效。')
    profile=data['profile']
    local=available()
    if any(profile[k] not in ('auto','off') and profile[k] not in local for k in LOCAL):
        raise ValueError('选择的模型已变动，请重新检测后选择。')
    FILE.parent.mkdir(parents=True,exist_ok=True)
    tmp=FILE.with_suffix('.'+secrets.token_hex(6)+'.tmp')
    try:
        tmp.write_text(json.dumps(profile,ensure_ascii=True),encoding='utf8')
        os.replace(tmp,FILE)
    finally:tmp.unlink(missing_ok=True)
    return inspect()
