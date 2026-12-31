"""Install the local embedding engine only under the AI Radar project."""
from __future__ import annotations
from pathlib import Path
import sys, subprocess, os, hashlib, urllib.request, time, platform, shutil

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / '.engine'
LIB = ENGINE / ('py%d%d' % sys.version_info[:2])
MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
VERSION = 'e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
FILES = {
    'tokenizer.json': (9081518, '2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8'),
    'onnx/model_quint8_avx2.onnx': (118453870, '98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f'),
}
RUNTIME = ['numpy==2.2.6','onnxruntime==1.22.1','tokenizers==0.21.4']

def valid_file(path,size,digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()==digest

def download(filename):
    size,digest=FILES[filename]
    dest=ENGINE/Path(filename).name
    if valid_file(dest,size,digest):return
    url=f'https://huggingface.co/{MODEL}/resolve/{VERSION}/{filename}?download=true'
    temp=dest.with_suffix('.partial')
    cli=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32'/'curl.exe'
    print('下载并校验',filename,flush=True)
    for attempt in range(3):
        try:
            if attempt and cli.is_file():
                subprocess.run([str(cli),'-q','--proto','=https','--proto-redir','=https','-fsSL','--max-redirs','5','--connect-timeout','12','--max-time','240','--max-filesize',str(size),'-o',str(temp),'--',url],check=True,timeout=245)
            else:
                with urllib.request.urlopen(url,timeout=50) as reply,temp.open('wb') as f:
                    if not reply.url.startswith('https://'):raise ValueError('需要 HTTPS')
                    while chunk:=reply.read(1048576):
                        f.write(chunk)
                        if f.tell()>size:raise ValueError('文件大小异常')
            if not valid_file(temp,size,digest):raise ValueError('模型文件不完整或 SHA-256 不符')
            os.replace(temp,dest)
            print('已校验',dest.name,flush=True)
            return
        except Exception as exc:
            print(type(exc).__name__,str(exc)[:160],flush=True)
            if attempt==2:raise
            time.sleep(2)

def dependencies():
    if not (LIB/'onnxruntime').is_dir() or not (LIB/'tokenizers').is_dir() or not (LIB/'numpy').is_dir():
        subprocess.run([sys.executable,'-m','pip','--disable-pip-version-check','--no-cache-dir','install','--only-binary=:all:','--target',str(LIB),'--index-url','https://pypi.org/simple','--no-compile',*RUNTIME],check=True)

if __name__=='__main__':
    from concurrent.futures import ThreadPoolExecutor
    ENGINE.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(download,f) for f in FILES]+[pool.submit(dependencies)]
        for job in jobs:job.result()
    sys.path.insert(0,str(LIB))
    import onnxruntime,tokenizers,numpy
    print('本地引擎就绪',onnxruntime.__version__,tokenizers.__version__,numpy.__version__)
