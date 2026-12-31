import { Converter } from "opencc-js";
const simplify = Converter({from:"twp",to:"cn"});
const simplified = text => /[發臺灣畫網軟體機雲種點開資訊與這說專報國對過爲為項時進問訓練數據體現實測試螢電腦層組達購學優導預傳業動視話運採圖驅記錄會應錢載賴領權屬]|[脈線雙無競戰議計檔則聲覽劃創聞環競廠]/u.test(text) ? simplify(text) : text;
// Chinese reading copy is kept separate from the source. Never translate an identifier
// (a GitHub repository, DOI, model ID) by guessing from its spelling.
const clean = value => typeof value === "string" ? value.replace(/\s+/gu, " ").trim() : "";
const han = s => (s.match(/\p{Script=Han}/gu) ?? []).length;
export const readable = s => {
  const value = clean(s);
  if (/[ぁ-ヿ가-힣]/.test(value)) return false;
  const count = han(value);
  return count >= 3 && count * 6 >= (value.match(/[a-z]/ig) ?? []).length;
};
function extract(value, max = 170) {
  const s = clean(value)
    .replace(/^(?:本文来自微信公众号|本文来自微信公众平台|本文来自|文章来源)[：: ]+[^。！？]{1,95}?(?:作者[：: ]+[^，。]{1,30}[，。]|。)/,"")
    .replace(/^原文标题[：:]\s*《[^》]+》\s*/,"")
    .replace(/^(?:原媒体 · |来源[：:]).{0,60}$/,"")
    .replace(/https?:\/\/\S+/g,"").trim();
  if (!readable(s)) return "";
  if (s.length <= max) return s;
  const start = s.slice(0,max);
  const stop = Math.max(start.lastIndexOf("。"),start.lastIndexOf("！"),start.lastIndexOf("？"));
  return stop > max * 0.38 ? start.slice(0,stop+1) : start.replace(/[…，、：； ]+$/,"")+"…";
}
const fold = s => clean(s).replace(/[^\p{L}\p{N}]/gu,"").toLowerCase();
const differs = (a,b) => !fold(a).includes(fold(b)) && !fold(b).startsWith(fold(a));
export function chineseCopy(raw, saved) {
  const original = clean(raw.title);
  // Invalidate generated text after the source changes a headline at the same URL.
  const valid = !saved?.sourceTitle || saved.sourceTitle === raw.title;
  const translated = valid && readable(saved?.title) ? clean(saved.title) : "";
  const blurb = valid ? extract(saved?.summary) : "";
  const intro = extract(raw.intro);
  const body = extract(raw.desc);
  const repo = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/i.test(raw.url || "");
  const native = readable(original);
  const fallback = (intro || blurb || body).split(/(?<=[。！？])\s*/u)[0].replace(/[。；]$/u,"");
  const heading = fallback.length <= 62 ? fallback : extract(fallback,58);
  const edited = valid && saved?.edited === true;
  const title = repo ? original : simplified(edited && translated ? translated : native ? original : translated || heading || original);
  const local = native && !edited && !repo ? [body,blurb,intro] : [blurb,intro,body];
  let summary = local.find(candidate => candidate && (repo || differs(title,candidate)));
  if (repo && summary?.startsWith(original)) summary = summary.slice(original.length).replace(/^\s*(?:是(?:一款|一个)?)?\s*/,"");
  if (!summary && !native && !repo && !translated && body.startsWith(title)) {
    summary = body.slice(title.length).replace(/^[。！？， ]+/,"");
  }
  if (!summary && title===original && !native && !local.some(Boolean)) {
    summary = clean(raw.desc).slice(0,360);
  }
  return {title,summary:summary ? simplified(summary) : null,originalTitle: title !== original ? original : null,
    machine: !native && !edited && !repo && title!==original,
    reason: edited && readable(saved.reason) ? clean(saved.reason) : null};
}
