import { useLoaderData, useSearchParams } from "react-router";
import { apiGet } from "../lib/api.server";
import { L } from "../lib/i18n";
import type { Screen } from "../components/shell/screens";
import { PhoneBar } from "../components/shell/PhoneBar";
import { ManualUpdate, dateLabel } from "../components/shell/RadarTools";
import { PillTabs } from "../components/ui/Tabs";
import { IconArrowUpRight, IconGithub } from "../components/icons";

const titles = {weekly:"周榜",overall:"总榜",daily:"日榜",monthly:"月榜"};
type Row = {rank:number; title:string; url:string; summary:string; language:string; added:number; total:number; score:number; topic:string};
type Board = {id:keyof typeof titles; asOf:string|null; stale:boolean; rows:Row[]};
export const handle: Screen = {tab:"me",name:L("GitHub 榜单","GitHub")};
export function meta() {return [{title:"GitHub 榜单 · 资讯雷达"}];}
export async function loader() {return apiGet<Board[]>("/api/site/github");}
export default function GitHub() {
  const data = useLoaderData<typeof loader>();
  const [params] = useSearchParams();
  const board = data.find(b=>b.id===params.get("tab")) ?? data[0]!;
  const period = board.id === "overall" ? "" : board.id === "weekly" ? "本周" : board.id === "monthly" ? "本月" : "今日";
  return (
    <div className="pb-6">
      <PhoneBar title="GitHub 榜单" />
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="hidden items-center gap-2 text-ui-heading-lg font-semibold lg:flex"><IconGithub size={24}/> GitHub 榜单</h1>
        <ManualUpdate/>
      </div>
      <div className="my-5 flex flex-wrap items-center justify-between gap-3">
        <PillTabs label="选择榜单" size="sm" layoutId="github-tabs" active={board.id}
          items={data.map(b=>({key:b.id,label:titles[b.id],to:"/github?tab="+b.id}))}/>
        <span className="text-ui-caption text-ink-4">{period ? "GitHub 趋势榜" : "按累计星标排序"} · {board.rows.length} 个项目 {board.stale ? " · 上次可用数据" : ""} {dateLabel(board.asOf)}</span>
      </div>
      {!board.rows.length && <p className="card p-6 text-ink-3">暂无榜单数据，点击手动更新后查看。</p>}
      <ol className="card divide-y divide-line-soft overflow-hidden">
        {board.rows.map((r,i)=>(
          <li key={r.url}>
            <a href={r.url} target="_blank" rel="noopener noreferrer" className="group flex items-start gap-3 px-3 py-4 transition-colors hover:bg-bg-sunk lg:gap-5 lg:p-5">
              <span className={"num w-7 shrink-0 text-center text-ui-body-lg font-bold "+(i<3 ? "text-accent":"text-ink-4")}>{r.rank || i+1}</span>
              <div className="min-w-0 flex-1">
                <h2 className="wrap-anywhere text-ui-body-lg font-semibold text-ink group-hover:text-accent">{r.title} <IconArrowUpRight className="inline text-ink-4" size={14}/></h2>
                <p className="my-1.5 wrap-anywhere text-ui-body-sm leading-relaxed text-ink-3">{r.summary || "暂无中文简介，点击查看项目原文"}</p>
                <div className="num flex flex-wrap items-center gap-x-4 gap-y-1 text-ui-caption text-ink-3">
                  {r.language && <span>{r.language}</span>}
                  {Number.isFinite(r.total) && <span>★ {r.total.toLocaleString("en-US")}</span>}
                  {period && Number.isFinite(r.added) && <span className="font-semibold text-accent">{period} +{r.added.toLocaleString("en-US")}</span>}
                  {r.topic && <span>{r.topic}</span>}
                  {Number.isFinite(r.score) && <span className="ml-auto">评分 {r.score}</span>}
                </div>
              </div>
            </a>
          </li>
        ))}
      </ol>
    </div>
  );
}
