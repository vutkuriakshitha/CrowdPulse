"use client";

import clsx from "clsx";
import type { TwinZoneCard } from "@/services/api";
import { BAND_META, Empty, RiskBadge } from "@/components/console/ui";
import { zoneBand } from "@/components/digital-twin/DigitalTwinMap";
import { featureLabel } from "@/components/risk/featureLabels";

function Stat({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="rounded-lg border border-line bg-soft/40 px-3 py-2.5">
      <div className="text-xs text-mist">{label}</div>
      <div className="mt-0.5 font-mono text-lg font-semibold text-ink tabular-nums">
        {value}
        {unit && <span className="ml-1 text-xs font-normal text-mist">{unit}</span>}
      </div>
    </div>
  );
}

/** Explanation bars: how much each factor pushed the score up (or down). */
export function ContributionBars({
  contributions,
  limit = 6,
}: {
  contributions: { feature: string; label?: string; value: number; contribution: number }[];
  limit?: number;
}) {
  const rows = [...contributions]
    .filter((c) => c && Number.isFinite(Number(c.contribution)) && Math.abs(Number(c.contribution)) > 0.001)
    .sort((a, b) => Math.abs(Number(b.contribution)) - Math.abs(Number(a.contribution)))
    .slice(0, limit);
  const max = Math.max(...rows.map((c) => Math.abs(Number(c.contribution))), 0.01);
  if (!rows.length) return <p className="text-sm text-mist">No contributing factors recorded.</p>;
  return (
    <ul className="space-y-3">
      {rows.map((c, i) => {
        const v = Number(c.contribution);
        return (
          <li key={`${c.feature}-${i}`}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
              <span className="text-ink">{featureLabel(c.feature, c.label)}</span>
              <span className={clsx("font-mono text-xs tabular-nums", v >= 0 ? "text-signal-orange" : "text-signal-green")}>
                {v >= 0 ? "+" : ""}
                {v.toFixed(2)}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-soft">
              <div
                className={clsx("h-full rounded-full", v >= 0 ? "bg-signal-orange/80" : "bg-signal-green/80")}
                style={{ width: `${Math.max(3, (Math.abs(v) / max) * 100)}%` }}
              />
            </div>
            <div className="mt-0.5 text-[11px] text-mist">measured value {Number(c.value).toFixed(2)}</div>
          </li>
        );
      })}
    </ul>
  );
}

export function ZoneDetailPanel({ zone }: { zone: TwinZoneCard | null }) {
  if (!zone) {
    return (
      <div className="panel">
        <Empty title="Select a zone">Click a zone on the map to see its live numbers and why it scored what it did.</Empty>
      </div>
    );
  }

  const band = zoneBand(zone);
  const meta = BAND_META[band];
  const metrics = zone.metrics;
  const forecast = Object.entries(zone.forecast_density ?? {});

  return (
    <div className="panel overflow-hidden">
      <div className="flex items-start justify-between gap-3 border-b border-l-4 border-line px-5 py-4" style={{ borderLeftColor: meta.hex }}>
        <div className="min-w-0">
          <div className="text-xs text-mist">Zone {zone.zone.code}</div>
          <h2 className="truncate text-lg font-semibold text-ink">{zone.zone.name}</h2>
          <div className="mt-2">
            <RiskBadge band={band} size="md" />
          </div>
        </div>
        <div className="text-right">
          <div className="text-xs text-mist">Risk score</div>
          <div className={clsx("text-4xl font-semibold leading-none tracking-tight tabular-nums", meta.text)}>
            {band === "none" ? "—" : Math.round(zone.risk.dcrs)}
          </div>
          <div className="mt-1 text-[11px] text-mist">out of 100</div>
        </div>
      </div>

      {band === "none" ? (
        <Empty title="No data for this zone yet">
          No camera footage covering this zone has been analysed, so no score is calculated. Upload a clip in Video
          Upload to monitor it.
        </Empty>
      ) : (
        <div className="space-y-6 p-5">
          <div className="grid grid-cols-2 gap-2.5">
            <Stat label="People" value={Number(metrics?.count ?? 0).toLocaleString()} />
            <Stat label="Density" value={Number(metrics?.density ?? 0).toFixed(2)} unit="/m²" />
            <Stat label="Mean speed" value={Number(metrics?.mean_speed ?? 0).toFixed(2)} unit="m/s" />
            <Stat label="Mixed movement" value={Number(metrics?.opposing_flow ?? 0).toFixed(2)} unit="0–1" />
            {zone.zone.area_m2 != null && <Stat label="Area" value={Number(zone.zone.area_m2).toLocaleString()} unit="m²" />}
            {zone.zone.capacity != null && <Stat label="Capacity" value={Number(zone.zone.capacity).toLocaleString()} unit="people" />}
          </div>

          <div>
            <h3 className="mb-3 text-sm font-semibold text-ink">Why this score</h3>
            <ContributionBars contributions={zone.explanation?.contributions ?? []} />
          </div>

          {forecast.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold text-ink">Forecast density</h3>
              <div className="flex flex-wrap gap-2">
                {forecast.map(([key, value]) => (
                  <span key={key} className="chip">
                    in {key} min <b className="font-mono text-ink">{Number(value).toFixed(2)}</b> /m²
                  </span>
                ))}
              </div>
            </div>
          )}

          {(zone.zone.exits ?? []).length > 0 && (
            <div className="text-sm text-mist">
              Exits: <span className="font-mono text-ink">{zone.zone.exits.join(", ")}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
