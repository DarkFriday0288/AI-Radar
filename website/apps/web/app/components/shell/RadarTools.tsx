import { useEffect, useState } from "react";
import { useLocation } from "react-router";
import { IconChart, IconChevronDown, IconDoc, IconGithub, IconGrid, IconHistory, IconMessage, IconPlug, IconRss, IconSearch, IconSparkles } from "../icons";
import { Link } from "../../lib/link";

const manual = { method:"POST", headers:{"X-Radar-Action":"manual"} };
const stages: Record<string,string> = {sources:"采集",market:"行情",score:"评分",summary:"摘要",translate:"译为中文",publish:"保存"};
type Progress = {state:string; asOf?:string; count?:number; stage?:string; at?:number; total?:number; made?:number; finished?:number};
const endpoint = "/_radar/update";

export function dateLabel(value?: string | null) {
  return value ? new Date(value).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}) : "";
}

export function ManualUpdate({canTranslate=false}:{canTranslate?:boolean}={}) {
  const [job, setJob] = useState<Progress>({state:"loading"});
  const busy = job.state === "running";
  useEffect(() => {
    if (!busy && job.state !== "loading") return;
    const abort = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const res = await fetch(endpoint,{signal:abort.signal,cache:"no-store"});
        if (!res.ok) throw Error();
        const next: Progress = await res.json();
        if (busy && next.state === "done") window.location.reload();
        else setJob(next);
      } catch { if (!abort.signal.aborted) setJob({state:"offline"}); }
    }, busy ? 1800 : 0);
    return () => {abort.abort(); window.clearTimeout(timer);};
  },[job,busy]);

  async function start(translate=false) {
    if (job.state === "offline") {setJob({state:"loading"});return;}
    setJob({state:"starting"});
    try {
      const res = await fetch(translate ? "/_radar/translate" : endpoint,manual);
      if (!res.ok) throw Error();
      setJob(await res.json());
    } catch {setJob({state:"offline"});}
  }
  const text = busy ? (stages[job.stage ?? ""] || "更新中") + (job.total && job.total > 1 ? " "+job.at+"/"+job.total : "")
    : job.state === "starting" ? "正在启动" : job.state === "offline" ? "重新连接" : "手动更新";
  return (
    <div className="ml-auto flex flex-wrap items-center justify-between gap-2 lg:justify-end">
      <span role="status" className="num text-ui-caption text-ink-4">
        {job.state === "error" ? "处理失败，请检查本地模型或采集设置" : job.state === "offline" ? "无法连接本地服务" :
          job.finished && Date.now()-job.finished<60000 && job.made != null ? "本轮补译 "+job.made+" 条" :
          job.asOf ? "更新于 "+dateLabel(job.asOf) : job.state === "idle" ? "尚无数据" : ""}
      </span>
      {canTranslate && !busy && job.state !== "starting" && <button type="button" onClick={()=>start(true)} disabled={job.state==="loading"}
        className="min-h-9 rounded-control border border-line px-3 text-ui-label font-medium text-accent hover:bg-bg-sunk touch:min-h-11"
        title="用本机模型翻译下一批外文资料，最多 320 条，无需重新采集">补译中文</button>}
      <button type="button" disabled={busy || job.state === "starting" || job.state === "loading"} onClick={()=>start()}
        title="从已启用的信息源采集一次并重新评分"
        className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-control bg-accent/10 px-3 text-ui-label font-semibold text-accent transition-colors hover:bg-accent/15 disabled:opacity-70 touch:min-h-11">
        <svg className={busy ? "animate-spin" : ""} width="15" height="15" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" fill="none" aria-hidden="true"><path d="M20 10a8.2 8.2 0 1 0-1.5 7M20 4v6h-6"/></svg>
        {text}
      </button>
    </div>
  );
}

const primary = [["research","深度研究",IconSearch],["qa","AI 问答",IconMessage],["knowledge","知识库",IconDoc]] as const;
const extra = [["tracking","课题追踪",IconHistory],["inbox","个人收件箱",IconGrid],["stocks","市场行情",IconChart],["digest","平衡简报",IconSparkles],["sources","信息源管理",IconRss],["models","模型设置",IconPlug]] as const;
export function RadarTools({ mobile=false }: {mobile?:boolean}) {
  const active = useLocation().pathname === "/github";
  const [message,setMessage] = useState("");
  async function open(view: string) {
    setMessage("");
    try {
      const response = await fetch("/_radar/open?view="+view,manual);
      if (!response.ok) throw Error();
    } catch {setMessage("无法打开独立窗口，请检查本地工作台和浏览器。");}
  }
  const row = "flex w-full min-h-10 touch:min-h-11 items-center gap-2.5 rounded-control px-2.5 text-ui-body-sm font-medium text-ink-3 hover:bg-bg-sunk hover:text-ink transition-colors";
  const entries = (tools: typeof primary | typeof extra) => tools.map(([key,text,Icon]) => (
    <button className={row} type="button" key={key} onClick={()=>open(key)} title={"在独立窗口打开"+text}>
      <span className="flex w-[22px] justify-center"><Icon size={17}/></span>{text}
    </button>
  ));
  return (
    <div className={mobile ? "card grid grid-cols-2 gap-1 p-2" : "flex flex-col gap-1"}>
      {!mobile && <h2 className="px-2.5 pb-1 pt-3.5 text-ui-caption-sm text-ink-4">工作台</h2>}
      <Link to="/github" aria-current={active ? "page" : undefined} className={row+(active ? " bg-accent/10 font-semibold text-ink" : "")}>
        <span className="flex w-[22px] justify-center"><IconGithub size={17}/></span>GitHub 榜单
      </Link>
      {entries(primary)}
      {mobile ? entries(extra) : (
        <details className="group">
          <summary className={row+" cursor-pointer list-none [&::-webkit-details-marker]:hidden"}>
            <span className="flex w-[22px] justify-center"><IconGrid size={17}/></span>更多工具
            <IconChevronDown size={14} className="ml-auto group-open:rotate-180"/>
          </summary>
          {entries(extra)}
        </details>
      )}
      {message && <span role="alert" className="col-span-full px-2 text-ui-caption text-hot">{message}</span>}
    </div>
  );
}
