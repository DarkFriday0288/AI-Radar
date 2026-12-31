import { useEffect } from "react";
import { redirect, useLoaderData, useNavigation, useSearchParams } from "react-router";
import type { Route } from "./+types/all";
import type { PoolResponse } from "@aihot/contracts/site";
import { parsePoolTab, poolTabValue } from "@aihot/contracts/pool-filters";
import { displayTagIn } from "@aihot/contracts/taxonomy";
import { SEO_TITLES, SITE, subjectAfter } from "@aihot/site";
import { ENGLISH } from "@aihot/contracts/english";
import { beijingTime } from "@aihot/contracts/time";
import { cachedPage, loadOr404, pagePathname } from "../lib/api.server";
import { pageReuse } from "../lib/page-reuse";
import { feedListPath, filterParams, hasFeedFilters, itemListLd, listPath, pageMeta, readFilters } from "../lib/seo";
import { ActiveFilters, CategoryTabs, FeedBar, FilterButton, PoolFilterButton, PoolFilterSummary, SearchField, TagClear } from "../features/feed/Filters";
import { PillTabs } from "../components/ui/Tabs";
import { DayList, Pagination } from "../features/feed/DayList";
import { EmptyState } from "../components/ui/Page";
import { ManualUpdate } from "../components/shell/RadarTools";
import { ShareButton } from "../components/ui/ShareButton";
import { IconChevronDown, IconSearch } from "../components/icons";
import { PhoneBar } from "../components/shell/PhoneBar";
import { isPhone, type Screen } from "../components/shell/screens";
import { openSearch } from "../features/search/SearchOverlay";
import { addRecentSearch } from "../lib/local-state";
import { formatCount } from "../lib/format";
import { Link } from "../lib/link";
import { apiIn, L, localeOf, localizePath, pagePath, translator, useLocale, useT } from "../lib/i18n";

export const handle: Screen = { tab: "featured", name: L("全部", "All") };
export { pageHeaders as headers } from "../lib/api.server";
export const { clientLoader, shouldRevalidate } = pageReuse<typeof loader>();

const scopes = ["AI","科技","商业","产品设计","科学","学习","GitHub","股票","all"];
const readScope = (params: URLSearchParams) => {
  const scope = params.get("scope");
  if (scope && scopes.includes(scope)) return scope;
  return params.has("tag") ? "all" : "AI";
};
function ScopePicker({scope}: {scope:string}) {
  const [params, setParams] = useSearchParams();
  const label = scope === "all" ? "所有频道" : scope;
  return (
    <label className="relative inline-flex shrink-0 items-center gap-1.5 rounded-control py-2 text-ui-label font-semibold text-ink hover:text-accent lg:py-0 lg:text-ui-heading-lg lg:leading-[1.3]">
      <span className="lg:hidden">{label}</span>
      <span className="hidden lg:inline">{scope === "all" ? "所有频道动态" : "全部 "+label+" 动态"}</span>
      <IconChevronDown size={16} className="text-ink-3"/>
      <select value={scope} aria-label="切换资讯频道" className="absolute inset-0 w-full cursor-pointer opacity-0" onChange={e=>{
        const next = new URLSearchParams(params);
        for (const key of ["page","tag","category","channel","tab"]) next.delete(key);
        if (e.target.value === "AI") next.delete("scope"); else next.set("scope",e.target.value);
        setParams(next);
      }}>
        {scopes.map(s=><option key={s} value={s}>{s==="all" ? "所有频道" : s}</option>)}
      </select>
    </label>
  );
}

const ALL_TITLE = L(subjectAfter("全部", "动态"), `All ${SITE.subject} News`);

export async function loader({ request }: Route.LoaderArgs) {
  const upstream = new Headers();
  const url = new URL(request.url);
  const locale = localeOf(pagePathname(request));
  const q = url.searchParams.get("q")?.trim().slice(0, 200) || null;
  const view = parsePoolTab(url.searchParams.get("tab"));
  const tab = poolTabValue({ ...view, tab: q ? view.tab : "time" });
  // Older deep-paging parameters (deep, anchorAt) still open a normal page.
  const page = Math.min(Math.max(Number.parseInt(url.searchParams.get("page") ?? "1", 10) || 1, 1), 50);
  const data = await loadOr404<PoolResponse>(
    listPath(apiIn("/pool", locale), { ...filterParams(readFilters(url.searchParams)), scope:readScope(url.searchParams), lang:url.searchParams.get("lang")==="all" ? null : "zh", q, tab, page: page > 1 ? page : null }),
    // The busy page keeps the search, so it can be tried again as it was.
    { responseHeaders: upstream, signal: request.signal, busyRedirect: localizePath(`/all/search-busy${url.search}`, locale) },
  );
  // Past the last page of what there is: the last page, with the same search and filters.
  if (data.total > 0 && data.page > data.pageCount) throw redirect(localizePath(pageHref(url.searchParams, data.pageCount), locale));
  // Only searches display the site-wide update time. An unrelated publication must not
  // change a filtered list's validator. Searches, in turn, never show the daily count.
  const pageData = q ? { ...data, todayCount: null } : { ...data, freshness: null };
  return cachedPage(60, { data: pageData }, upstream);
}

export function meta({ loaderData, location }: Route.MetaArgs) {
  const locale = localeOf(location.pathname);
  const t = translator(locale);
  const f = loaderData?.data.filters;
  const q = f?.q;
  const page = loaderData?.data.page ?? 1;
  const path = listPath("/all", { ...(f && filterParams(f)), q, tab: f && poolTabValue({ ...f, tab: q ? f.tab : "time" }), page: page > 1 ? page : null });
  const filtered = !!q || hasFeedFilters(f);
  const title = `${q ? t(`搜索：${q}`, `Search: ${q}`) : filtered ? t(ALL_TITLE) : t(SEO_TITLES.all, ENGLISH?.seoTitles.all ?? SEO_TITLES.all)}${page > 1 ? t(` · 第 ${page} 页`, ` · Page ${page}`) : ""}`;
  // The first page stands in search for the whole list; later pages only shift its reports along, and
  // their links stay followed so every report is still reached.
  const noindex = filtered || page > 1;
  return pageMeta({
    locale,
    title,
    description: t(
      `${SITE.name} 按时间汇总${subjectAfter("最新", "资讯")}，从快讯、媒体报道到社交平台原帖。可按频道、类别和标签筛选，支持中英文搜索。`,
      `Follow the latest ${SITE.subject} news and social posts in chronological order. Filter by channel, category or tag, or search in English and Chinese.`,
    ),
    path,
    noindex,
    jsonLd: noindex ? undefined : itemListLd(path, title, loaderData?.data.items.map((i) => i.title) ?? [], locale),
  });
}

const ALL_BACK = L("全部", "All");

function pageHref(params: URLSearchParams, page: number) {
  return feedListPath("/all", params, { page: page > 1 ? page : null });
}

export default function AllPage() {
  const { data } = useLoaderData<typeof loader>();
  const [params] = useSearchParams();
  const navigation = useNavigation();
  const t = useT();
  const locale = useLocale();
  const f = data.filters;
  const busy = navigation.state === "loading" && !!navigation.location && pagePath(navigation.location.pathname) === "/all";
  const { channel, category } = filterParams(f);
  // A new search from here keeps the list's filter and, for a search, the chosen order (as the phone search does).
  const scope = readScope(params);
  const showAll = params.get("lang") === "all";
  const switched = new URLSearchParams(params);
  switched.delete("page");
  if (showAll) switched.delete("lang"); else switched.set("lang","all");
  const keep = { channel, category, lang:showAll ? "all":null, scope:params.get("scope"), tab: poolTabValue(f) };
  const searchTabHref = (tab: "time" | "relevance") => feedListPath("/all", params, { tab: tab === "relevance" ? tab : null });
  const shownTag = f.tag ? displayTagIn(f.tag, locale) : null;
  const filtered = hasFeedFilters(f);
  const clearFilters = feedListPath("/all", params, { category: null, channel: null, tag: null, fields: null, minScore: null });
  const title = f.q ? t(`搜索“${f.q}”`, `Search: “${f.q}”`) : f.tag ? (shownTag ? `#${shownTag}` : t("标签筛选", "Tag filter")) : null;
  const updated = data.freshness && beijingTime(data.freshness);
  const found = data.total >= 2000 ? t("2000+", "2,000+") : formatCount(data.total, locale);
  // Only the applied public filters and page travel with this link. Search results stay private.
  const share = f.q ? null : {
    title: t(ALL_TITLE),
    path: listPath("/all", { ...filterParams(f), scope:params.get("scope"), lang:showAll ? "all":null, tab: poolTabValue({ ...f, tab: "time" }), page: data.page > 1 ? data.page : null }),
  };
  const phoneShare = share && <ShareButton {...share} iconOnly className="-mr-2 flex justify-end lg:hidden" />;
  // Searches are remembered in this browser for the phone search (listed in the privacy notice).
  useEffect(() => {
    if (f.q) addRecentSearch(f.q);
  }, [f.q]);
  // Older phone links (/all?search=1) opened the search field; they open the search now.
  useEffect(() => {
    if (params.get("search") === "1" && isPhone()) openSearch(f.q ?? "");
  }, []);

  return (
    <div className="pb-6">
      {/* Phones: the feed bar, or for a search the query (tap to change it) and back to 全部. */}
      {f.q ? (
        <PhoneBar
          back={{ to: feedListPath("/all", params, { q: null }), label: ALL_BACK }}
          center={
            <button type="button" onClick={(event) => openSearch(f.q ?? "", event.currentTarget)} className="flex h-11 min-w-0 max-w-full items-center gap-2 rounded-full bg-well px-3.5 text-ui-body text-ink ring-1 ring-inset ring-line-soft">
              <IconSearch size={16} className="shrink-0 text-ink-4" />
              <span className="truncate">{f.q}</span>
            </button>
          }
          actions={<FilterButton base="/all" category={f.category} channel={f.channel} />}
        />
      ) : (
        <FeedBar base="/all" category={f.category} channel={f.channel} />
      )}
      <ActiveFilters base="/all" category={f.category} channel={f.channel} tag={f.tag} />

      {/* Desktop, as on 精选: the title, then one filter row with the search field aligned on the right. */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 max-lg:pb-2">
        {title ? <h1 className="sr-only lg:not-sr-only lg:min-w-0 lg:wrap-anywhere lg:text-ui-heading-lg lg:font-semibold lg:leading-[1.3] lg:text-ink">{title}</h1>
          : <h1><ScopePicker scope={scope}/></h1>}
        {f.tag && !f.q && <TagClear base="/all" tag={f.tag} />}
        <Link to={"/all"+(switched.size ? "?"+switched.toString() : "")} preventScrollReset
          aria-label={showAll ? "切换到中文阅读" : "查看全部语言，包括未翻译的原文"}
          title={showAll ? "只看有中文内容的条目" : "点击显示尚未翻译的原文"}
          className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full border border-line bg-surface px-2.5 text-ui-caption font-medium text-accent hover:bg-bg-sunk lg:ml-1">
          <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M2 5h12M8 2v3m3 0c0 5-4 10-9 12M5 9q2 4 6 6m1 6 5-12 5 12m-8-5h6"/></svg>
          {showAll ? "全部语言" : "中文"}
        </Link>
        <ManualUpdate canTranslate={showAll} />
        <div className="hidden shrink-0 items-center gap-1.5 lg:flex">
          <PoolFilterButton />
          {share && <ShareButton {...share} />}
        </div>
      </div>
      <div className="mb-5 mt-4 hidden items-center justify-between gap-4 lg:flex">
        <CategoryTabs base="/all" category={f.category} channel={f.channel} layoutId="all-cat-desk" className="min-w-0" />
        <SearchField defaultValue={f.q ?? ""} keep={keep} />
      </div>
      <PoolFilterSummary />
      {data.historyTopic && (
        <Link to={`/topics/${data.historyTopic.slug}`} className="card card-hover mb-4 flex items-center justify-between gap-3 px-4 py-3 text-ui-body font-semibold text-accent">
          {t(`查看 ${data.historyTopic.name} 的发展历程`, `Explore the history of ${data.historyTopic.name}`)}
          <span aria-hidden="true">→</span>
        </Link>
      )}

      {f.q && (
        <div className="mb-3 mt-1 flex flex-wrap items-center justify-between gap-2 lg:mt-0">
          <PillTabs
            size="xs"
            layoutId="all-search-sort"
            label={t("搜索排序", "Sort results")}
            active={f.tab}
            items={(["time", "relevance"] as const).map((tab) => ({
              key: tab,
              label: tab === "time" ? t("按时间（搜标题和摘要）", "Newest (titles and summaries)") : t("按相关度（含正文）", "Most relevant (with full text)"),
              to: searchTabHref(tab),
            }))}
          />
          <span className="text-ui-caption text-ink-4">
            {t(
              <>找到 <span className="num">{found}</span> 条 · 更新于 <span className="num">{updated}</span></>,
              <><span className="num">{found}</span> {data.total === 1 ? "result" : "results"} · updated <span className="num">{updated}</span> GMT+8</>,
            )}
          </span>
        </div>
      )}

      <div className={`transition-opacity ${busy ? "opacity-55 delay-150" : ""}`}>
        {data.items.length === 0 ? (
          <div className="mt-2 lg:card">
            {!showAll && <Link className="block pt-5 text-center text-ui-label text-accent underline" to={"/all?"+switched.toString()}>在全部语言中查找</Link>}
            {phoneShare}
            <EmptyState
              title={t("没有找到相关内容", "Nothing found")}
              action={
                (f.q && f.tab === "time") || filtered ? (
                  <span className="flex flex-wrap justify-center gap-x-5 gap-y-1">
                    {f.q && f.tab === "time" && (
                      <Link to={searchTabHref("relevance")} className="inline-flex min-h-11 items-center text-ui-label font-medium text-accent hover:underline lg:min-h-0 touch:min-h-11">
                        {t("试试“按相关度”，连正文一起搜", "Try “Most relevant” to search the full text too")}
                      </Link>
                    )}
                    {filtered && (
                      <Link to={clearFilters} rel={clearFilters.includes("?") ? "nofollow" : undefined} className="inline-flex min-h-11 items-center text-ui-label font-medium text-accent hover:underline lg:min-h-0 touch:min-h-11">
                        {t("去掉筛选", "Clear filters")}
                      </Link>
                    )}
                  </span>
                ) : undefined
              }
            >
              {f.q ? t("换个关键词试试。", "Try different keywords.") : t("这个筛选下暂时没有内容。", "Nothing here with these filters yet.")}
            </EmptyState>
          </div>
        ) : (
          <DayList items={data.items} todayCount={f.q ? null : data.todayCount} tagTopics={data.tagTopics} fields={f.fields}
            phoneShare={phoneShare} />
        )}
      </div>
      <Pagination page={data.page} pageCount={data.pageCount} href={(p) => pageHref(params, p)} />
      {data.page >= 50 && <p className="mt-4 text-center text-ui-caption text-ink-4">{t("最多提供 50 页，更早的内容请使用搜索或主题页。", "Only the first 50 pages are shown. For older news, use Search or Topics.")}</p>}
    </div>
  );
}
