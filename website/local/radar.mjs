import { existsSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { spawn, spawnSync } from 'node:child_process';
import { createInterface } from 'node:readline';
import { chineseCopy, readable } from './chinese.mjs';
import { makeFeed } from './feed.mjs';

export const root = resolve(import.meta.dirname, '../..');
const data = join(root, 'data');
const json = name => JSON.parse(readFileSync(join(data, name), 'utf8'));
const revision = () => ['status.json','items.json','reader-zh.json','reader-edits.json'].map(name => statSync(join(data, name), {throwIfNoEntry:false})?.mtimeMs).join('/');
let cached, stamp;
let run = { state: 'idle' };

export function snapshot() {
  if (cached && (run.state === 'running' || stamp === revision())) return cached;
  const next = revision();
  try {
    const empty = next.startsWith('//');
    const saved = empty ? {} : json('status.json');
    const rows = empty ? [] : json('items.json');
    const translations = existsSync(join(data,'reader-zh.json')) ? json('reader-zh.json') : {};
    if (existsSync(join(data,'reader-edits.json'))) {
      for (const [id,copy] of Object.entries(json('reader-edits.json'))) {
        if (copy?.sourceTitle) translations[id] = {...copy,edited:true};
      }
    }
    cached = makeFeed(rows, saved, translations);
    cached.boards = boards(saved,translations);
    stamp = next;
  } catch (err) {
    if (!cached) throw err;
    console.error('读取本地快照失败，保留上一版', err.message);
  }
  return cached;
}

export function progress() {
  const feed = snapshot();
  return {...run, asOf: feed.status.asOf ?? null, count: feed.items.length};
}
export const running = () => run.state === 'running';

// Resolve only on a manual update. No shell, downloads or scripts from the request.
function pythonExecutable() {
  if (process.env.RADAR_PY) return process.env.RADAR_PY;
  const windows = process.platform === 'win32';
  const venv = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python');
  if (existsSync(venv)) return venv;
  if (!windows) return 'python3';
  for (const [exe, args] of [
    ['uv.exe', ['--no-python-downloads', 'python', 'find', '3.10']],
    ['py.exe', ['-3', '-X', 'utf8', '-c', 'import sys; print(sys.executable)']],
  ]) {
    const result = spawnSync(exe, args, {
      cwd: root, windowsHide: true, encoding: 'utf8', timeout: 3000, stdio: ['ignore','pipe','ignore']
    });
    const path = result.stdout?.trim();
    if (result.status === 0 && path && existsSync(path)) return path;
  }
  return 'python.exe';
}

export function collect(translateOnly=false) {
  if (running()) return progress();
  const before = snapshot().status.asOf;
  const task = translateOnly ? ['src/chinese_reader.py','--progress'] : ['src/radar.py','--progress','--chinese'];
  const child = spawn(pythonExecutable(), ['-X','utf8','-B', ...task], {
    cwd: root, windowsHide: true, shell: false, stdio: ['ignore','pipe','ignore']
  });
  run = {state:'running', stage:translateOnly ? 'translate' : 'sources', started:Date.now()};
  createInterface({input:child.stdout}).on('line', line => {
    if (line.startsWith("TRANSLATED ")) {run.made=Number(line.split(" ")[1]);return;}
    if (!line.startsWith('RADAR ')) return;
    const [,stage,at,total] = line.split(' ');
    run.stage = stage;
    run.at = Number(at);
    run.total = Number(total);
  });
  child.once('error', () => {run = {state:'error'};});
  child.once('close', code => {
    const made = run.made;
    run = {state:'error'};
    if (code === 0 && (translateOnly || snapshot().status.asOf !== before)) {
      run = {state:'done', ...(translateOnly ? {made,finished:Date.now()} : {})};
    }
  });
  return progress();
}

// Open only known tools in the same dedicated browser profile as the original launcher.
// No file URL, arbitrary command, profile path or API key comes from the browser.
export async function openDesk(view) {
  const page = join(root,'ai-radar.html');
  if (!['research','qa','knowledge','tracking','sources','models','inbox','stocks','digest','trends'].includes(view)) return false;
  if (!existsSync(page)) throw new Error('请先手动更新数据');
  const folders = [process.env['ProgramFiles(x86)'],process.env.ProgramFiles,process.env.LOCALAPPDATA].filter(Boolean);
  const exe = ['Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe']
    .flatMap(path => folders.map(dir => join(dir,path))).find(existsSync);
  if (!exe || !process.env.LOCALAPPDATA) throw new Error('需要 Edge 或 Chrome');
  const id = createHash('sha256').update(page.toUpperCase()).digest('hex').slice(0,24).toUpperCase();
  const profile = join(process.env.LOCALAPPDATA, 'PixelHub', 'PixelHub-Radar-'+id);
  await new Promise((accept,reject) => {
    const win = spawn(exe, ['--no-first-run','--no-default-browser-check','--disable-background-mode','--disable-sync',
      '--disable-background-networking','--user-data-dir='+profile,'--app='+pathToFileURL(page).href+'#'+view],
      {stdio:'ignore',detached:true});
    win.once('error',reject);
    win.once('spawn',()=>{win.unref();accept();});
  });
  return true;
}

export function boards({github = {}},translations = {}) {
  return ['weekly','overall','daily','monthly'].map(id => {
    const board = (id === 'weekly' ? github.weeks?.[0] : github[id]) || {};
    return {id, asOf: board.asOf ?? null, stale: Boolean(board.stale || (id==='weekly' && github.stale)),
      rows: (board.rows || []).filter(r => /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/i.test(r.url))
        .map(row => {
          const {rank,title,url,language,added,total,score,topic} = row;
          const copy = chineseCopy({...row,desc:row.desc||row.summary},translations[row.uid]);
          const summary = [copy.summary,row.intro,row.summary,row.desc].find(readable);
          return {rank,title,url,summary:summary || "",language,added,total,score,topic};
        })};
  });
}
