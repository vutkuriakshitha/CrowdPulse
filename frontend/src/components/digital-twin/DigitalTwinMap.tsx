"use client";

import { useId } from "react";
import { TwinZoneCard } from "@/services/api";
import { BAND_META, Band, RiskLegend, toBand } from "@/components/console/ui";

/** Shape glyph drawn inside the SVG map (mirrors BandShape in ui.tsx). */
function MapShape({ band, x, y, s = 9 }: { band: Band; x: number; y: number; s?: number }) {
  const c = BAND_META[band].hex;
  const h = s / 2;
  if (band === "green") return <circle cx={x} cy={y} r={h} fill={c} />;
  if (band === "yellow") return <path d={`M${x} ${y - h}L${x + h} ${y + h}H${x - h}Z`} fill={c} />;
  if (band === "orange") return <path d={`M${x} ${y - h}L${x + h} ${y}L${x} ${y + h}L${x - h} ${y}Z`} fill={c} />;
  if (band === "red") return <rect x={x - h} y={y - h} width={s} height={s} rx={1.5} fill={c} />;
  return <circle cx={x} cy={y} r={h - 0.5} fill="none" stroke={c} strokeWidth={1.4} strokeDasharray="2 1.6" />;
}

export function zoneBand(z: TwinZoneCard): Band {
  return z.monitored === false ? "none" : toBand(z.risk?.band);
}

/**
 * Light floor-plan view of the venue. Each zone is filled with its risk tint, outlined in the
 * band colour, and labelled with code, band word + shape, score and people count, so the map
 * reads correctly without relying on colour.
 */
export function DigitalTwinMap({
  zones,
  peakZoneCode,
  highlight = true,
  heightClass = "h-[380px]",
  selectedCode,
  onSelect,
  showLegend = true,
}: {
  zones: TwinZoneCard[];
  peakZoneCode?: string | null;
  highlight?: boolean;
  heightClass?: string;
  selectedCode?: string | null;
  onSelect?: (code: string) => void;
  showLegend?: boolean;
}) {
  const uid = useId().replace(/:/g, "");
  const width = 720;
  const height = 380;
  const pad = 24;

  const allPts = zones.flatMap((z) => z.zone.polygon || []);
  const xs = allPts.map((p) => p[0]);
  const ys = allPts.map((p) => p[1]);
  const minX = Math.min(...xs, 0);
  const maxX = Math.max(...xs, 1);
  const minY = Math.min(...ys, 0);
  const maxY = Math.max(...ys, 1);
  // Keep the plan's aspect ratio so zones are not stretched.
  const scale = Math.min((width - pad * 2) / (maxX - minX || 1), (height - pad * 2) / (maxY - minY || 1));
  const offX = (width - (maxX - minX) * scale) / 2;
  const offY = (height - (maxY - minY) * scale) / 2;
  const sx = (x: number) => offX + (x - minX) * scale;
  const sy = (y: number) => offY + (y - minY) * scale;

  const counts: Partial<Record<Band, number>> = {};
  for (const z of zones) {
    const b = zoneBand(z);
    counts[b] = (counts[b] || 0) + 1;
  }

  return (
    <div className="relative">
      <div className="overflow-hidden rounded-lg border border-line bg-canvas">
        <svg viewBox={`0 0 ${width} ${height}`} className={`${heightClass} w-full`} role="img" aria-label="Venue zone map coloured by risk band">
          <defs>
            <pattern id={`grid-${uid}`} width="24" height="24" patternUnits="userSpaceOnUse">
              <path d="M24 0H0V24" fill="none" stroke="rgb(var(--c-line))" strokeWidth="1" />
            </pattern>
            <pattern id={`hatch-${uid}`} width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="8" height="8" fill="rgb(var(--c-soft))" />
              <line x1="0" y1="0" x2="0" y2="8" stroke="rgb(var(--c-line))" strokeWidth="3" />
            </pattern>
          </defs>
          <rect x={0} y={0} width={width} height={height} fill={`url(#grid-${uid})`} />

          {zones.map((z) => {
            const pts = z.zone.polygon || [];
            const poly = pts.map((p) => `${sx(p[0])},${sy(p[1])}`).join(" ");
            const band = zoneBand(z);
            const meta = BAND_META[band];
            const selected = selectedCode === z.zone.code;
            const isPeak = highlight && band !== "none" && z.zone.code === peakZoneCode;
            const cx = pts.reduce((a, p) => a + p[0], 0) / Math.max(pts.length, 1);
            const cy = pts.reduce((a, p) => a + p[1], 0) / Math.max(pts.length, 1);
            const px = sx(cx);
            const py = sy(cy);
            const cardW = 132;
            const cardH = 66;
            const score = band === "none" ? "—" : Math.round(z.risk?.dcrs ?? 0).toString();
            const people = band === "none" ? "Not monitored" : `${(z.metrics?.count ?? 0).toLocaleString()} people`;

            return (
              <g
                key={z.zone.id}
                className={onSelect ? "cursor-pointer outline-none" : undefined}
                onClick={onSelect ? () => onSelect(z.zone.code) : undefined}
                onKeyDown={onSelect ? (e) => (e.key === "Enter" || e.key === " ") && onSelect(z.zone.code) : undefined}
                role={onSelect ? "button" : undefined}
                tabIndex={onSelect ? 0 : undefined}
                aria-label={`Zone ${z.zone.code} ${z.zone.name}: ${meta.label}${band === "none" ? "" : `, score ${score}`}`}
              >
                <polygon
                  points={poly}
                  fill={band === "none" ? `url(#hatch-${uid})` : meta.tintHex}
                  stroke={selected ? "rgb(var(--c-accent))" : meta.hex}
                  strokeWidth={selected ? 3.5 : isPeak ? 2.5 : 1.5}
                  strokeLinejoin="round"
                />
                <rect
                  x={px - cardW / 2}
                  y={py - cardH / 2}
                  width={cardW}
                  height={cardH}
                  rx={10}
                  fill="rgb(var(--c-panel))"
                  stroke={selected ? "rgb(var(--c-accent))" : "rgb(var(--c-line))"}
                  strokeWidth={selected ? 1.5 : 1}
                />
                <text x={px - cardW / 2 + 10} y={py - 12} fill="rgb(var(--c-ink))" fontSize={13} fontWeight={600} fontFamily="Inter, system-ui, sans-serif">
                  Zone {z.zone.code}
                </text>
                <text x={px + cardW / 2 - 10} y={py - 12} textAnchor="end" fill={meta.textHex} fontSize={16} fontWeight={700} fontFamily="Inter, system-ui, sans-serif">
                  {score}
                </text>
                <MapShape band={band} x={px - cardW / 2 + 15} y={py + 6} />
                <text x={px - cardW / 2 + 24} y={py + 10} fill={meta.textHex} fontSize={12} fontWeight={600} fontFamily="Inter, system-ui, sans-serif">
                  {meta.label}
                  {isPeak ? " · peak" : ""}
                </text>
                <text x={px - cardW / 2 + 10} y={py + 26} fill="rgb(var(--c-mist))" fontSize={11} fontFamily="Inter, system-ui, sans-serif">
                  {people}
                </text>
              </g>
            );
          })}

          {!zones.length && (
            <text x={width / 2} y={height / 2} textAnchor="middle" fill="rgb(var(--c-mist))" fontSize={14} fontFamily="Inter, system-ui, sans-serif">
              Waiting for the venue layout…
            </text>
          )}
        </svg>
      </div>

      {showLegend && (
        <div className="mt-3">
          <RiskLegend counts={counts} compact />
        </div>
      )}
    </div>
  );
}
