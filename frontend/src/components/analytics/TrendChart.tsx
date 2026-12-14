"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fetchTrends, TrendResponse } from "@/services/api";
import { BAND_META, Empty, Skeleton } from "@/components/console/ui";

const INK = "rgb(var(--c-ink))";
const MIST = "rgb(var(--c-mist))";
const LINE = "rgb(var(--c-line))";
const ACCENT = "rgb(var(--c-accent-4))";
const SCORE = "rgb(var(--c-accent))";

/** Risk score and density over time for the busiest zone, with the four risk bands shaded behind. */
export function TrendChart({ height = 280 }: { height?: number }) {
  const [data, setData] = useState<TrendResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetchTrends()
        .then((d) => {
          if (!alive) return;
          setData(d);
          setError(null);
        })
        .catch(() => {
          if (!alive) return;
          setError("Trend data is unavailable right now.");
        })
        .finally(() => alive && setLoaded(true));
    };
    load();
    const id = window.setInterval(load, 10000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  // Only measured series are plotted. The backend returns source "none" with no points
  // when a zone has no history (older backends sent a made-up "synthetic_twin" line).
  const measured = !!data && data.source !== "none" && !String(data.source || "").startsWith("synthetic");
  const points = measured ? data?.points || [] : [];

  return (
    <section className="panel flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3.5">
        <div>
          <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Risk and density over time</h2>
          <p className="mt-0.5 text-xs text-mist">
            {data?.zone_code ? `Zone ${data.zone_code}` : "Busiest zone"}
            {measured && data?.source ? ` · from ${data.source === "detection_run" ? "the latest analysed clip" : "stored risk snapshots"}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-4 text-xs text-mist">
          <span className="flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded" style={{ background: SCORE }} /> Risk score
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded" style={{ background: ACCENT }} /> Density /m²
          </span>
        </div>
      </div>

      <div className="flex-1 p-4">
        {!loaded ? (
          <Skeleton className="w-full" />
        ) : points.length > 0 ? (
          <div style={{ height }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
                {(["green", "yellow", "orange", "red"] as const).map((b, i) => (
                  <ReferenceArea
                    key={b}
                    yAxisId="score"
                    y1={[0, 40, 60, 80][i]}
                    y2={[40, 60, 80, 100][i]}
                    fill={BAND_META[b].tintHex}
                    fillOpacity={0.38}
                    ifOverflow="hidden"
                  />
                ))}
                <CartesianGrid stroke={LINE} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="t"
                  stroke={MIST}
                  minTickGap={28}
                  axisLine={{ stroke: LINE }}
                  fontSize={11}
                  tickLine={false}
                  tickFormatter={(v) => (typeof v === "number" ? `${v.toFixed(0)}s` : String(v))}
                />
                <YAxis yAxisId="score" domain={[0, 100]} stroke={MIST} fontSize={11} tickLine={false} axisLine={false} width={34} />
                <YAxis yAxisId="density" orientation="right" stroke={MIST} fontSize={11} tickLine={false} axisLine={false} width={40} />
                <Tooltip
                  contentStyle={{
                    background: "rgb(var(--c-panel))",
                    border: `1px solid ${LINE}`,
                    borderRadius: 12,
                    color: INK,
                    fontSize: 12,
                    boxShadow: "0 8px 24px rgb(12 25 48 / 0.14)",
                  }}
                  labelFormatter={(v) => (typeof v === "number" ? `t = ${v.toFixed(1)} s` : String(v))}
                  formatter={(value: number, name: string) => [Number(value).toFixed(2), name]}
                />
                <Line yAxisId="score" type="monotone" dataKey="dcrs" name="Risk score" stroke={SCORE} strokeWidth={2.2} dot={false} />
                <Line yAxisId="density" type="monotone" dataKey="density" name="Density /m²" stroke={ACCENT} strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty title="No measured trend yet">{error || "Analyse a CCTV clip to see how risk and density change over time."}</Empty>
        )}
      </div>
    </section>
  );
}
