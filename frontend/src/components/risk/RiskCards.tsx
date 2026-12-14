"use client";

import clsx from "clsx";
import { TwinZoneCard } from "@/services/api";
import { BAND_META, Empty, RiskBadge } from "@/components/console/ui";
import { ContributionBars } from "@/components/console/ZoneDetailPanel";
import { zoneBand } from "@/components/digital-twin/DigitalTwinMap";

/** Explainable risk per zone, highest first. High and Critical zones open by default. */
export function RiskCards({ zones, limit = 3 }: { zones: TwinZoneCard[]; limit?: number }) {
  const monitored = (zones ?? []).filter((z) => z.monitored !== false);
  const unmonitored = (zones ?? []).filter((z) => z.monitored === false);
  const sorted = [...monitored].sort((a, b) => Number(b.risk.dcrs) - Number(a.risk.dcrs)).slice(0, limit);

  return (
    <section className="panel">
      <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <div>
          <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Explainable risk</h2>
          <p className="mt-0.5 text-xs text-mist">Each score broken down into the factors that raised it</p>
        </div>
      </div>

      <div className="space-y-3 p-4">
        {sorted.map((z) => {
          const band = zoneBand(z);
          const m = BAND_META[band];
          return (
            <details
              key={z.zone.id}
              className="group rounded-lg border border-line bg-panel transition-colors hover:border-line-strong"
              open={band === "red" || band === "orange"}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-lg px-4 py-3 hover:bg-soft/50">
                <div className="min-w-0">
                  <div className="truncate text-sm font-semibold text-ink">
                    Zone {z.zone.code} <span className="font-normal text-mist">· {z.zone.name}</span>
                  </div>
                  <div className="mt-0.5 text-xs text-mist">
                    {z.metrics.count} people · {z.metrics.density.toFixed(2)} /m² · {z.metrics.mean_speed.toFixed(2)} m/s
                  </div>
                  {z.timing?.minutes_to_critical != null && (
                    <div className="mt-0.5 text-xs font-semibold text-signal-red">
                      {z.timing.minutes_to_critical === 0
                        ? `At crush-risk density (${z.timing.critical_density}+ /m²)`
                        : `Crush-risk density in about ${z.timing.minutes_to_critical} min`}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <RiskBadge band={band} score={z.risk.dcrs} />
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-mist transition-transform group-open:rotate-180" aria-hidden>
                    <path d="m6 9 6 6 6-6" />
                  </svg>
                </div>
              </summary>
              <div className="border-t border-line px-4 py-4">
                {(z.explanation?.contributions ?? []).length ? (
                  <ContributionBars contributions={z.explanation.contributions ?? []} limit={5} />
                ) : (
                  <p className="whitespace-pre-wrap text-sm text-mist">{z.explanation?.narrative || "No explanation available yet."}</p>
                )}
              </div>
            </details>
          );
        })}

        {!sorted.length && (
          <Empty title="No zone has been scored yet">Upload and analyse a CCTV clip to calculate risk scores.</Empty>
        )}
        {unmonitored.length > 0 && (
          <p className="px-1 text-xs text-mist">
            No data yet for {unmonitored.map((z) => `Zone ${z.zone.code}`).join(", ")}. These zones are not scored.
          </p>
        )}
      </div>
    </section>
  );
}
