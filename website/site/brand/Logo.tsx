import { SITE } from "../site.ts";

/** The two radar rings and the moving sweep also work on their own in a compact rail. */
function Radar({ spinning = false, signal = "currentColor" }: { spinning?: boolean; signal?: string }) {
  return (
    <g fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round">
      <path d="M41 24A17 17 0 1 1 24 7" />
      <path d="M34 24A10 10 0 1 1 24 14" opacity=".64" />
      <g style={spinning ? { transformOrigin: "24px 24px", animation: "spin-slow 1.1s linear infinite" } : undefined}>
        <path d="M24 24L36 12" />
        <circle cx="36" cy="12" r="4" fill={signal} stroke="none" />
      </g>
      <circle cx="24" cy="24" r="3.5" fill="currentColor" stroke="none" />
    </g>
  );
}

export function Wordmark({ size = 24, className = "", title = SITE.name }: { size?: number; className?: string; title?: string }) {
  return (
    <span className={`inline-flex items-center gap-[.38em] whitespace-nowrap font-extrabold leading-none tracking-[.025em] ${className}`} style={{ fontSize: Math.round(size * 0.82) }} aria-label={title} role="img">
      <svg className="shrink-0 text-accent-contrast max-[359px]:hidden" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
        <rect width="48" height="48" rx="13" fill="var(--accent)" />
        <Radar signal="var(--radar-signal)" />
      </svg>
      <span aria-hidden="true">{SITE.name}</span>
    </span>
  );
}

export function RingMark({ className = "", spinning = false }: { className?: string; spinning?: boolean }) {
  return (
    <svg viewBox="3 3 42 42" className={className} aria-hidden="true">
      <Radar spinning={spinning} />
    </svg>
  );
}
