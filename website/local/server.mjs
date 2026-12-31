import { createServer } from 'node:http';
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { mkdirSync, writeFileSync, renameSync, readFileSync, existsSync } from 'node:fs';
import { join, extname, resolve } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { snapshot, progress, collect, running, openDesk } from './radar.mjs';
import { feedApi } from './feed.mjs';
import { editionApi } from './editions.mjs';

const port = Number(process.env.RADAR_PORT || 18750);
if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('Invalid port');
const host = '127.0.0.1:' + port;
const origin = 'http://' + host;
const key = process.env.PIXEL_LAUNCH_KEY || randomBytes(32).toString('hex');
delete process.env.PIXEL_LAUNCH_KEY;
const sign = message => createHmac('sha256', key).update(message).digest('hex');
process.env.SITE_URL = origin;
process.env.NODE_ENV = 'production';
// React and the bundled SSR renderer must select the same build on first import.
const {createRequestHandler} = await import('react-router');

const site = resolve(import.meta.dirname,'..');
const dist = process.env.RADAR_PREVIEW === '1' && port !== 18750 ? 'build-check' : 'build';
const build = await import('../apps/web/'+dist+'/server/index.js');
const fail = (status) => Response.json({error:status},{status});
function api({pathname,searchParams}) {
  if (!pathname.startsWith('/api/site/')) return fail(404);
  const path = pathname.slice('/api/site'.length);
  const feed = snapshot();
  if (path === '/github') return Response.json(feed.boards);
  if (path === '/contact') return Response.json({wechatQr:null,feishuQr:null,makerAvatar:null});
  if (path === '/changelog') return Response.json(JSON.parse(readFileSync(join(site,'site/changelog.json'),'utf8')));
  const value = feedApi(path,searchParams,feed) ?? editionApi(path,searchParams,feed);
  return value === undefined ? fail(404) : Response.json(value);
}

build.entry.module.setLocalApiTransport(async path => api(new URL(path,origin)));
const render = createRequestHandler(build,'production');
const mime = {'.css':'text/css','.js':'text/javascript','.svg':'image/svg+xml','.png':'image/png',
  '.jpg':'image/jpeg','.woff2':'font/woff2','.webp':'image/webp','.ico':'image/x-icon'};
function asset(path) {
  let file;
  if (/^\/assets\/[\w.-]+$/.test(path)) file = join(site,'apps/web',dist,'client',path);
  if (/^\/(?:logo\.svg|favicon\.ico|(?:apple-icon|icon|icon-192)\.png)$/.test(path)) file = join(site,'site/brand',path);
  if (/^\/topic-icons\/[a-z0-9-]+\.svg$/.test(path)) file = join(site,'site/brand/topics',path.slice('/topic-icons/'.length));
  if (!file) return;
  const type = mime[extname(file)];
  return type && existsSync(file) ? new Response(readFileSync(file),{headers:{'Content-Type':type}}) : fail(404);
}

const escapeXml = v => String(v ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
function rss() {
  const entries = snapshot().items.filter(i=>i.selected).slice(0,50).map(i =>
    '<item><title>'+escapeXml(i.title)+'</title><link>'+origin+'/items/'+encodeURIComponent(i.id)+
    '</link><description>'+escapeXml(i.summary)+'</description></item>');
  return new Response('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>资讯雷达</title><link>'+
    origin+'/</link><description>本地精选</description>'+entries.join('')+'</channel></rss>',
    {headers:{'Content-Type':'application/rss+xml; charset=utf-8'}});
}

let closing = false;
async function handle(req) {
  const {headers:h,method} = req;
  if (h.host !== host || !/^\/(?![\\/])/.test(req.url)) return fail(403);
  const url = new URL(req.url,origin);
  const path = url.pathname;
  if (url.origin !== origin || (h.origin && h.origin !== origin)) return fail(403);
  if (closing) return fail(503);
  if (!h.origin && path === '/_pixel/status' && method === 'GET') {
    const headers = {'X-Zane-Radar':'loopback-v1'};
    const nonce = h['x-pixel-challenge'];
    if (/^[0-9a-f]{32}$/.test(nonce)) headers['X-Pixel-Proof'] = sign('probe:'+nonce);
    return Response.json({app:'AI-Radar'},{headers});
  }
  if (!h.origin && method === 'POST' && path === '/_pixel/stop') {
    const provided = Buffer.from(h['x-pixel-stop'] || '');
    const expected = Buffer.from(sign('stop'));
    if (expected.length !== provided.length || !timingSafeEqual(expected,provided)) return fail(403);
    if (running()) return fail(409);
    closing = true;
    server.close();
    return Response.json({ok:true},{headers:{Connection:'close'}});
  }
  if (method === 'POST') {
    if (h.origin !== origin || h['x-radar-action'] !== 'manual') return fail(403);
    if (path === '/_radar/update') return Response.json(collect(),{status:202});
    if (path === '/_radar/translate') return Response.json(collect(true),{status:202});
    if (path === '/_radar/open') return (await openDesk(url.searchParams.get('view'))) ? Response.json({ok:true}) : fail(400);
    return fail(404);
  }
  if (method !== 'GET' && method !== 'HEAD') return fail(405);
  if (['same-site','cross-site'].includes(h['sec-fetch-site']) && h['sec-fetch-mode'] !== 'navigate') return fail(403);
  if (path === '/api/health') return Response.json({app:'AI-Radar',...progress()});
  if (path === '/_radar/update') return Response.json(progress());
  if (path.startsWith('/api/')) return api(url);
  if (path === '/feed.xml') return rss();
  if (path === '/robots.txt') return new Response('User-agent: *\nDisallow: /\n');
  if (path === '/manifest.webmanifest') return Response.json({name:'资讯雷达',short_name:'资讯雷达',lang:'zh-CN',
    start_url:'/',scope:'/',display:'standalone',background_color:'#18171d',theme_color:'#155850',
    icons:[{src:'/icon-192.png',sizes:'192x192',type:'image/png'},{src:'/icon.png',sizes:'512x512',type:'image/png'}]});
  const file = asset(path);
  if (file) return file;
  const headers = new Headers();
  for (const name of ['user-agent','accept','x-react-router-response']) {
    if (h[name]) headers.set(name,h[name]);
  }
  return render(new Request(url,{method,headers}));
}

const server = createServer(async (req,res) => {
  try {
    const result = await handle(req);
    result.headers.forEach((value,k)=>res.setHeader(k,value));
    res.setHeader('Cache-Control',req.url.startsWith('/assets/') && result.ok ? 'private, max-age=31536000, immutable' : 'no-store');
    res.setHeader('X-Content-Type-Options','nosniff');
    res.setHeader('X-Frame-Options','DENY');
    res.setHeader('Referrer-Policy','no-referrer');
    res.setHeader('Cross-Origin-Resource-Policy','same-origin');
    res.setHeader('Content-Security-Policy',"frame-ancestors 'none'; base-uri 'self'; object-src 'none'; connect-src 'self'; script-src 'self' 'unsafe-inline'");
    res.statusCode = result.status;
    if (!result.body || req.method === 'HEAD') return res.end();
    await pipeline(Readable.fromWeb(result.body),res);
  } catch (err) {
    if (res.destroyed) return;
    console.error('无法处理本地请求',err);
    if (!res.headersSent) res.writeHead(500,{'Content-Type':'text/plain; charset=utf-8'});
    res.end('暂时无法读取资讯，请检查本地数据文件。');
  }
});
snapshot();
server.listen(port,'127.0.0.1',()=>{
  if (port === 18750 && process.env.LOCALAPPDATA) {
    const dir = join(process.env.LOCALAPPDATA,'PixelServicePanel');
    mkdirSync(dir,{recursive:true});
    const dest = join(dir,'service-18750.key');
    const tmp = dest+'.'+process.pid+'.tmp';
    writeFileSync(tmp,key,{flag:'wx',mode:0o600});
    renameSync(tmp,dest);
  }
  console.log('资讯雷达 '+origin+'/');
});
