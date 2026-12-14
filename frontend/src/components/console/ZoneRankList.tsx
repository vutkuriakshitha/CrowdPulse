"use client";

import clsx from "clsx";
import { TwinZoneCard } from "@/services/api";
import { BAND_META, RiskBadge } from "@/components/console/ui";
import { zoneBand } from "@/components/digital-twin/DigitalTwinMap";

/** Every zone ranked by risk score: who is worst, how bad, and the key numbers at a glance. */
export function ZoneRankList({
  zones,
  selectedCode,
  onSelect,
}: {
  zones: TwinZoneCard[];
  selectedCode?: string | null;
  onSelect?: (code: string) => void;
}) {
  const sorted = [...zones].sort((a, b) => {
    const am = a.monitored === false ? -1 : a.risk.dcrs;
    const bm = b.monitored === false ? -1 : b.risk.dcrs;
    return bm - am;
  });
  return (
    <div className="panel flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
        <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Zones by risk</h2>
        <span className="text-xs text-mist">{sorted.length} zones</span>
      </div>
      <ul className="divide-y divide-line">
        {sorted.map((z) => {
          const band = zoneBand(z);
          const m = BAND_META[band];
          const Tag = onSelect ? "button" : "div";
          return (
            <li key={z.zone.id}>
              <Tag
                {...(onSelect ? { type: "button" as const, onClick: () => onSelect(z.zone.code) } : {})}
                className={clsx(
                  "block w-full px-5 py-3 text-left transition-colors",
                  onSelect && "hover:bg-soft/60",
                  selectedCode === z.zone.code && "bg-accent-soft/60",
                )}
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold text-ink">
                      Zone {z.zone.code} <span className="font-normal text-mist">· {z.zone.name}</span>
                    </div>
                  </div>
                  <RiskBadge band={band} score={band === "none" ? null : z.risk.dcrs} size="sm" />
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-soft">
                  {band !== "none" && (
                    <div className={clsx("h-full rounded-full", m.bg)} style={{ width: `${Math.min(100, Math.max(2, z.risk.dcrs))}%` }} />
                  )}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-mist">
                  {band === "none" ? (
                    <span>No video analysed for this zone yet</span>
                  ) : (
                    <>
                      <span>
                        <b className="font-mono font-medium text-ink">{z.metrics.count}</b> people
                      </span>
                      <span>
                        <b className="font-mono font-medium text-ink">{z.metrics.density?.toFixed(2)}</b> /m²
                      </span>
                      <span>
                        <b className="font-mono font-medium text-ink">{z.metrics.mean_speed?.toFixed(2)}</b> m/s
                      </span>
                    </>
                  )}
                </div>
              </Tag>
            </li>
          );
        })}
        {!sorted.length && <li className="px-5 py-6 text-sm text-mist">No zones yet. Upload a clip in Video Upload.</li>}
      </ul>
    </div>
  );
}
