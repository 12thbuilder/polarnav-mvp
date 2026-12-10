import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { api } from "./lib/api";
import { MapView } from "./components/MapView";
import { BottomStrip, Legend, LeftPanel, TopBar } from "./components/Chrome";
import { Alerts, HistoryPanel, IceDetection, MapDetails, RoutePlanner, SettingsPanel, TITLES, Vessels } from "./components/Sections";
import { Button } from "./components/ui/button";
import { useApp } from "./state";

export default function App() {
  const { s, set } = useApp();
  const [cursor, setCursor] = useState<[number, number] | null>(null);
  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 60_000 });
  const grids = useQuery({ queryKey: ["grids"], queryFn: api.grids, refetchInterval: 300_000 });
  const places = useQuery({ queryKey: ["places"], queryFn: api.places, staleTime: Infinity });
  const all = grids.data ?? [];
  const grid = useMemo(() => {
    const list = all.filter((g) => g.preferred && g.temporal === s.temporal);
    return list.find((g) => g.id === s.gridId) ?? list.at(-1) ?? null;
  }, [all, s.temporal, s.gridId]);
  const online = !status.isError;

  return (
    <div className="flex h-full flex-col">
      <TopBar status={status.data} online={online} />
      <div className="flex min-h-0 flex-1">
        <LeftPanel places={places.data ?? []} />
        <main className="relative min-w-0 flex-1" aria-label="Map workspace">
          <MapView grid={grid} places={places.data ?? []} onCursor={setCursor} />
          {s.layers.seaice && <Legend grid={grid} />}
          {grids.isSuccess && !grid && (
            <div className="absolute left-1/2 top-4 -translate-x-1/2 rounded-[var(--radius-md)] border border-line bg-navy/95 px-3 py-2 text-mist" role="status">
              No sea-ice grid has been ingested yet. Run <span className="num text-neutral">python -m polarnav backfill</span>.</div>)}
          {status.isError && !status.data && (
            <div className="absolute left-1/2 top-4 -translate-x-1/2 rounded-[var(--radius-md)] border border-caution/50 bg-navy/95 px-3 py-2 text-caution" role="alert">
              Cannot reach the PolarNav API. Retrying automatically.</div>)}
          {!s.rightOpen && <Button variant="subtle" size="icon" className="absolute right-2 top-2" aria-label="Open details panel" onClick={() => set({ rightOpen: true })}><PanelRightOpen /></Button>}
        </main>
        {s.rightOpen && (
          <aside className="scroll-thin flex w-[360px] shrink-0 flex-col overflow-y-auto border-l border-line bg-slate" aria-label={TITLES[s.section]}>
            <div className="sticky top-0 z-10 flex h-10 items-center justify-between border-b border-line bg-slate px-3">
              <h1 className="text-[13px] font-semibold text-neutral">{TITLES[s.section]}</h1>
              <Button variant="ghost" size="icon" aria-label="Collapse details panel" onClick={() => set({ rightOpen: false })}><PanelRightClose /></Button>
            </div>
            <div className="p-3">
              {s.section === "map" && <MapDetails grid={grid} />}
              {s.section === "route" && <RoutePlanner grid={grid} places={places.data ?? []} />}
              {s.section === "ice" && <IceDetection status={status.data} grid={grid} grids={all} />}
              {s.section === "vessels" && <Vessels />}
              {s.section === "alerts" && <Alerts />}
              {s.section === "history" && <HistoryPanel grids={all} grid={grid} status={status.data} />}
              {s.section === "settings" && <SettingsPanel status={status.data} />}
            </div>
          </aside>)}
      </div>
      <BottomStrip status={status.data} grid={grid} cursor={cursor} />
    </div>
  );
}
