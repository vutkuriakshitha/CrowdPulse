"use client";

import { useEffect, useState } from "react";
import { fetchHotspots, HotspotRow } from "@/services/api";
import { Empty, RiskBadge, Skeleton } from "@/components/console/ui";

/** Zones ranked by combined current risk and historical pattern, from GET /analytics/hotspots. */
export function HotspotPanel() {
  const [rows, setRows] = useState<HotspotRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetchHotspots()
        .then((d) => {
          if (!alive) return;
          setRows(d.hotspots || []);
          setError(null);
        })
        .catch((e) => alive && setError(e instanceof Error ? e.message : "Hotspots unavailable"));
    load();
    const id = window.setInterval(load, 15000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  return (
    <section className="panel">
      <div className="border-b border-line px-5 py-3.5">
        <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Hotspot ranking</h2>
        <p className="mt-0.5 text-xs text-mist">Zones ranked by current risk and past pattern, with the suggested response</p>
      </div>
      {rows === null && !error ? (
        <div className="space-y-2 p-5">
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-full" />
        </div>
      ) : error ? (
        <Empty title="Hotspots unavailable">{error}</Empty>
      ) : rows && rows.length ? (
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Zone</th>
                <th>Current risk</th>
                <th className="text-right">Density /m²</th>
                <th className="text-right">Hist. score</th>
                <th>Suggested response</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.zone_code}>
                  <td className="font-mono text-mist">{r.rank}</td>
                  <td>
                    <span className="font-semibold text-ink">{r.zone_code}</span> <span className="text-mist">{r.zone_name}</span>
                  </td>
                  <td>
                    <RiskBadge band={r.band} score={r.current_dcrs} size="sm" />
                  </td>
                  <td className="text-right font-mono">{Number(r.current_density ?? 0).toFixed(2)}</td>
                  <td className="text-right font-mono" title={r.history_samples ? `Average of ${r.history_samples} saved risk scores` : "No saved history yet"}>
                    {r.historical_score == null ? <span className="text-mist">—</span> : Number(r.historical_score).toFixed(2)}
                  </td>
                  <td className="max-w-[340px] text-sm text-ink">{r.recommendation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title="No hotspots yet">Hotspots appear once zones have been analysed.</Empty>
      )}
    </section>
  );
}
