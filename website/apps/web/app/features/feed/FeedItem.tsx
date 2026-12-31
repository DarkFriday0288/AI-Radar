// One report in a feed. Desktop (≥ 700px): a white card beside the time rail. Phones: a compact row with
// the time in the source line, the bookmark at hand, a short reason and duplicate reports
// behind one button that opens a sheet. One markup, two presentations. The card is a link as a whole, so
// addresses in its text read short as plain words.
import { memo } from "react";
import { shortAddresses } from "@aihot/contracts/addresses";
import { IntentLink } from "../../components/ui/IntentLink";
import type { GroupInfo, GroupReport, FeedItemSummary, TimelineFilters } from "@aihot/contracts/site";
import { categoryLabel, displayTagIn } from "@aihot/contracts/taxonomy";
import { ITEM_COPY } from "@aihot/site";
import { ENGLISH } from "@aihot/contracts/english";
import { SelectedBadge } from "../../components/ui/Badge";
import { ScoreLabel } from "../../components/ui/Score";
import { beijingTime } from "@aihot/contracts/time";
import { MediaThumbs, SourceLine, StarButton, readTone } from "./parts";
import { GroupButton, GroupSources, showsSources } from "./ReadingGroup";
import { QuotedLine } from "../item/QuotedPost";
import { rememberPreview } from "../item/preview";
import { Link } from "../../lib/link";
import { useLocale, useT } from "../../lib/i18n";

// Syndicated stories sometimes use the headline again as the entire summary.
// Compare only complete lines, leaving the original text and reader view intact.
function lineKey(value?: string | null) {
  return value?.trim().replace(/\s+/gu, " ").replace(/[。.]+$/u, "") ?? "";
}

export interface FeedItemProps {
  item: FeedItemSummary;
  group?: GroupInfo | null;
  /** The event's other developments of the day, folded under this card (the home timeline). */
  developments?: GroupReport[];
  filters?: TimelineFilters;
  read?: boolean;
  onOpen?: (id: string) => void;
  /** Show category and tags under the text (全部动态, topics, search). */
  showTags?: boolean;
  /** Tags that belong to a topic page: those link to /topics/<slug> instead of a noindex filter. */
  tagTopics?: Record<string, string>;
  /** Current topic page's slug, so cards there do not repeat a self-link tag. */
  currentTopicSlug?: string;
  /** Show the fields that matched the reader's filters before other tags. */
  fields?: string[];
  /** The time the item sits at in its list; phones show it in the source line (desktop: on the rail). */
  at?: string;
}

export const FeedItem = memo(function FeedItem({ item, group, developments, filters, read = false, onOpen, showTags = false, tagTopics, currentTopicSlug, fields, at }: FeedItemProps) {
  const t = useT();
  const locale = useLocale();
  const isX = item.channel === "x" && !!item.x;
  const headline = isX ? "" : lineKey(item.title);
  const summary = lineKey(item.summary);
  const reason = lineKey(item.reason);
  const showReason = !!reason && reason !== headline && reason !== summary;
  const category = showTags && item.category ? categoryLabel(item.category, locale) : null;
  const open = () => {
    rememberPreview(item);
    onOpen?.(item.id);
  };
  const folds = showsSources(group) || !!developments?.length;
  const match = (tag: string) => Number(fields?.includes(tagTopics?.[tag] ?? ""));
  const tags = showTags
    ? (fields?.length ? [...item.tags].sort((a, b) => match(b) - match(a)) : item.tags)
        .flatMap((tag) => {
          if (currentTopicSlug && tagTopics?.[tag] === currentTopicSlug) return [];
          const label = displayTagIn(tag, locale);
          if (!label || label === category) return [];
          const slug = tagTopics?.[tag];
          return [{ tag, label, to: slug ? `/topics/${slug}` : `/all?tag=${encodeURIComponent(tag)}`, nofollow: !slug }];
        })
        .slice(0, 3)
    : [];

  return (
    <article className="relative min-w-0 lg:card lg:card-hover lg:px-[18px] lg:py-[15px] xl:px-5" data-item-id={item.id}>
      <header className="flex min-h-[22px] items-center gap-1.5 text-ui-caption-lg leading-[18px] text-ink-4 lg:min-h-6 lg:gap-2 lg:text-ui-label">
        <SourceLine item={item} className="font-medium text-ink-3" />
        {at && (
          <time dateTime={at} className="mono shrink-0 text-ui-caption lg:hidden">
            · {beijingTime(at)}
          </time>
        )}
        {item.machine && <span className="shrink-0 rounded bg-bg-sunk px-1.5 text-ui-caption-sm text-ink-3" title="本机自动翻译，可在详情核对原文">机译</span>}
        {/* Only mixed lists need a badge to distinguish picks from other stories. */}
        {showTags && item.selected && !item.sameEvent && (
          <span className="hidden lg:inline-flex">
            <SelectedBadge />
          </span>
        )}
        <span className="ml-auto flex shrink-0 items-center gap-1 pl-2 lg:gap-2">
          <span className="feed-score hidden lg:inline-flex">
            <ScoreLabel score={item.score} />
          </span>
          <span className="feed-score inline-flex lg:hidden">
            <ScoreLabel score={item.score} compact />
          </span>
          <span className="-my-[11px] -mr-3 inline-flex lg:-my-1 lg:mr-0">
            <StarButton item={item} className="size-11 lg:size-[26px] lg:touch:before:absolute lg:touch:before:-inset-[9px] lg:touch:before:content-['']" />
          </span>
        </span>
      </header>

      {isX ? (
        item.summary ? <p className={`feed-copy mt-1.5 whitespace-pre-line text-ui-body leading-[1.75] line-clamp-5 lg:mt-2 lg:line-clamp-4 ${readTone(read, "text-ink")}`}>
          <IntentLink viewTransition to={`/items/${item.id}`} onClick={open} className="after:absolute after:inset-0 after:content-['']">
            {shortAddresses(item.summary)}
          </IntentLink>
        </p> : <IntentLink viewTransition to={`/items/${item.id}`} onClick={open} aria-label={t(`查看 ${item.x!.authorName} 的帖子`, `View ${item.x!.authorName}'s post`)} className="absolute inset-0" />
      ) : (
        <>
          <h3 className={`feed-copy mt-1.5 line-clamp-3 text-ui-subheading-sm font-bold leading-[1.5] lg:line-clamp-none lg:text-ui-heading-sm lg:leading-[1.55] ${readTone(read, "text-ink")}`}>
            <IntentLink viewTransition to={`/items/${item.id}`} onClick={open} className="transition-colors after:absolute after:inset-0 after:content-[''] hover:text-accent">
              {item.title}
            </IntentLink>
          </h3>
          {item.summary && summary && summary !== headline && (
            <p className="feed-copy mt-1.5 line-clamp-3 text-ui-body leading-[1.75] text-ink-3 lg:leading-[1.8]">
              {shortAddresses(item.summary)}
            </p>
          )}
        </>
      )}

      {isX && item.x!.media.length > 0 && <MediaThumbs media={item.x!.media} className="mt-2.5" />}
      {isX && item.x!.quoted?.text && <QuotedLine quoted={item.x!.quoted} />}

      {(tags.length > 0 || category) && (
        <div className="mt-2 hidden flex-wrap gap-x-3 gap-y-1 text-ui-caption-lg text-ink-4 lg:flex">
          {category && (
            <Link to={`/all?category=${item.category}`} rel="nofollow" className="relative z-10 font-medium text-ink-3 hover:text-accent">
              {category}
            </Link>
          )}
          {tags.map(({ tag, label, to, nofollow }) => (
            <Link key={tag} to={to} rel={nofollow ? "nofollow" : undefined} className="relative z-10 hover:text-accent">
              #{label}
            </Link>
          ))}
        </div>
      )}

      {item.sameEvent && (
        <p className="relative z-10 mt-2 line-clamp-1 text-ui-caption-lg text-ink-4">
          {t("同一件事，精选收录的是", "Same story in Top Picks: ")}
          <Link viewTransition to={`/items/${item.sameEvent.id}`} className="text-ink-3 transition-colors hover:text-accent">
            {t(`《${item.sameEvent.title}》`, `“${item.sameEvent.title}”`)}
          </Link>
        </p>
      )}
      {folds && (
        <div className="mt-2 hidden lg:block">
          <GroupSources group={group} developments={developments} filters={filters} parentId={item.id} />
        </div>
      )}

      {showReason && (
        <p className="feed-copy mt-2 line-clamp-2 text-ui-label-lg leading-[1.7] text-note lg:mt-2.5 lg:line-clamp-none lg:text-ui-body-sm">
          <span className="mr-2 whitespace-nowrap font-semibold text-accent-ink">{t(ITEM_COPY.reasonLabel, ENGLISH?.reasonLabel ?? ITEM_COPY.reasonLabel)}</span>
          {item.reason}
        </p>
      )}

      {/* Phones: the developments and the duplicate reports open in a sheet. */}
      {folds && <GroupButton group={group} developments={developments} filters={filters} parentId={item.id} />}
    </article>
  );
});
