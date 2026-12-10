import { AlertOctagon, AlertTriangle, Bell, CircleCheck, CircleSlash, Clock, Info, Siren } from "lucide-react";
import type { Alert } from "../lib/api";
import { cn } from "../lib/cn";
import { fmtUtc } from "../lib/format";

/** Freshness / classification tag: icon + text, never colour alone. */
export function Tag({ label, className }: { label: string; className?: string }) {
  const map: Record<string, [React.ElementType, string]> = {
    "Latest NSIDC data": [CircleCheck, "text-safe border-safe/40"],
    Stale: [Clock, "text-caution border-caution/50"],
    Unavailable: [CircleSlash, "text-mist border-line"],
    Observed: [CircleCheck, "text-neutral border-line"],
    Derived: [Info, "text-mist border-line"],
    Historical: [Clock, "text-mist border-line"],
    "Not configured": [CircleSlash, "text-mist border-line"],
    Preliminary: [AlertTriangle, "text-caution border-caution/50"],
    Snapshot: [Clock, "text-caution border-caution/50"],
  };
  const [Icon, cls] = map[label] ?? [Info, "text-mist border-line"];
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-[var(--radius-sm)] border px-1.5 py-px text-[11px] font-medium", cls, className)}>
      <Icon className="size-3" aria-hidden />{label}
    </span>
  );
}

const LEVELS = {
  informational: [Info, "Informational", "text-mist"],
  advisory: [Bell, "Advisory", "text-neutral"],
  caution: [AlertTriangle, "Caution", "text-caution"],
  warning: [AlertOctagon, "Warning", "text-critical"],
  critical: [Siren, "Critical", "text-critical"],
} as const;

export function AlertRow({ a }: { a: Alert }) {
  const [Icon, name, cls] = LEVELS[a.level];
  return (
    <li className="border-b border-line py-2.5 last:border-0">
      <div className={cn("flex items-center gap-1.5 text-[11px] font-semibold", cls)}>
        <Icon className="size-3.5" aria-hidden />{name}
        <span className="num ml-auto font-normal text-mist">{a.time ? fmtUtc(a.time) : ""}</span>
      </div>
      <p className="mt-1 font-medium text-neutral">{a.what}</p>
      <p className="text-[12px] text-mist">Where: {a.where}</p>
      {a.detail && <p className="mt-0.5 text-[12px] text-mist">{a.detail}</p>}
      <p className="mt-1 text-[12px] text-neutral"><span className="text-mist">Next step: </span>{a.next_step}</p>
    </li>
  );
}

export function Field({ k, v, mono = true }: { k: string; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-[3px]">
      <dt className="text-mist">{k}</dt>
      <dd className={cn("text-right text-neutral", mono && "num")}>{v}</dd>
    </div>
  );
}

export function SectionTitle({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between">
      <h2 className="text-[12px] font-semibold text-mist">{children}</h2>{aside}
    </div>
  );
}
