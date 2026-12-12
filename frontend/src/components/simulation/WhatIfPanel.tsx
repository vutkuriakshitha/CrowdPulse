"use client";

import { useMemo, useState } from "react";
import clsx from "clsx";
import { ApiError, runWhatIf, WhatIfResult } from "@/services/api";
import { BAND_META, Empty, Notice, RiskBadge, bandOfScore, toBand } from "@/components/console/ui";

const EXIT_OPTIONS = ["", "Gate-A", "Gate-B", "Gate-C", "Gate-D", "Gate-E"];
const ZONE_OPTIONS = ["", "A", "B", "C", "D"];
const HORIZONS = [5, 10];

type Props = {
  exits?: string[];
  zoneCodes?: string[];
};

export function WhatIfPanel({ exits, zoneCodes }: Props) {
  const exitChoices = useMemo(() => {
    const fromVenue = (exits || []).filter(Boolean);
    if (fromVenue.length) return ["", ...Array.from(new Set(fromVenue))];
    return EXIT_OPTIONS;
  }, [exits]);

  const zoneChoices = useMemo(() => {
    const fromVenue = (zoneCodes || []).filter(Boolean);
    if (fromVenue.length) return ["", ...fromVenue];
    return ZONE_OPTIONS;
  }, [zoneCodes]);

  const [closeExit, setCloseExit] = useState("Gate-C");
  const [rain, setRain] = useState(0);
  const [vip, setVip] = useState("");
  const [holdIngress, setHoldIngress] = useState(false);
  const [horizon, setHorizon] = useState(10);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onRun = async (preset?: "gate-c" | "rain" | "vip") => {
    let nextExit = closeExit;
    let nextRain = rain;
    let nextVip = vip;
    let nextHold = holdIngress;

    if (preset === "gate-c") {
      nextExit = "Gate-C";
      nextRain = 0;
      nextVip = "";
      nextHold = false;
      setCloseExit("Gate-C");
      setRain(0);
      setVip("");
      setHoldIngress(false);
    } else if (preset === "rain") {
      nextExit = "";
      nextRain = 20;
      nextVip = "";
      setCloseExit("");
      setRain(20);
      setVip("");
    } else if (preset === "vip") {
      nextExit = "";
      nextRain = 0;
      nextVip = "B";
      setCloseExit("");
      setRain(0);
      setVip("B");
    }

    setLoading(true);
    setError(null);
    try {
      const data = await runWhatIf({
        name:
          preset === "gate-c"
            ? "Close Gate-C"
            : preset === "rain"
              ? "Heavy rainfall"
              : preset === "vip"
                ? "VIP ingress Zone B"
                : "Ops what-if",
        close_exits: nextExit ? [nextExit] : [],
        rainfall_mm_h: nextRain,
        vip_zone: nextVip || null,
        hold_ingress: nextHold,
        horizon_minutes: horizon,
      });
      setResult(data);
    } catch (e) {
      setResult(null);
      setError(e instanceof ApiError ? e.message : "Simulation API unavailable");
    } finally {
      setLoading(false);
    }
  };

  const delta = result?.dcrs_delta;
  const rising = typeof delta === "number" && delta > 0.05;
  const base = result?.baseline_peak_dcrs ?? null;
  const peak = result?.predicted_peak_dcrs ?? null;

  const presetBtn = (key: "gate-c" | "rain" | "vip", label: string, hint: string) => (
    <button
      type="button"
      onClick={() => onRun(key)}
      disabled={loading}
      className="rounded-xl border border-line bg-panel px-3 py-2.5 text-left transition-colors hover:border-accent/60 hover:bg-accent-soft/40 disabled:opacity-50"
    >
      <div className="text-sm font-semibold text-ink">{label}</div>
      <div className="mt-0.5 text-xs text-mist">{hint}</div>
    </button>
  );

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      <section className="panel xl:col-span-5">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold text-ink">Build a scenario</h2>
          <p className="mt-0.5 text-xs text-mist">Change conditions and predict risk {horizon} minutes ahead from the live state.</p>
        </div>
        <div className="space-y-5 p-5">
          <div>
            <div className="field-label">Quick scenarios</div>
            <div className="grid gap-2 sm:grid-cols-3">
              {presetBtn("gate-c", "Close Gate-C", "Exit blocked")}
              {presetBtn("rain", "Heavy rain", "20 mm/h")}
              {presetBtn("vip", "VIP in Zone B", "Extra ingress")}
            </div>
          </div>

          <div>
            <label className="field-label" htmlFor="wi-exit">Close an exit</label>
            <select id="wi-exit" className="field" value={closeExit} onChange={(e) => setCloseExit(e.target.value)}>
              {exitChoices.map((e) => (
                <option key={e || "none"} value={e}>
                  {e || "None (keep all exits open)"}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="field-label" htmlFor="wi-rain">Rainfall (mm/h)</label>
              <input id="wi-rain" type="number" min={0} max={80} className="field" value={rain} onChange={(e) => setRain(Number(e.target.value))} />
            </div>
            <div>
              <label className="field-label" htmlFor="wi-h">Look ahead</label>
              <select id="wi-h" className="field" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
                {HORIZONS.map((h) => (
                  <option key={h} value={h}>
                    {h} minutes
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="field-label" htmlFor="wi-vip">VIP movement into</label>
            <select id="wi-vip" className="field" value={vip} onChange={(e) => setVip(e.target.value)}>
              {zoneChoices.map((z) => (
                <option key={z || "none"} value={z}>
                  {z ? `Zone ${z}` : "None"}
                </option>
              ))}
            </select>
          </div>

          <label className="flex items-center gap-2.5 text-sm text-ink">
            <input
              type="checkbox"
              checked={holdIngress}
              onChange={(e) => setHoldIngress(e.target.checked)}
              className="h-4 w-4 rounded border-line accent-[rgb(15,118,110)]"
            />
            Hold ingress at entry zones
          </label>

          <button type="button" onClick={() => onRun()} disabled={loading} className="btn-primary w-full">
            {loading ? (
              <>
                <span className="spinner spinner-on-accent" aria-hidden /> Simulating…
              </>
            ) : (
              `Predict the next ${horizon} minutes`
            )}
          </button>
          {error && <Notice tone="error">{error}</Notice>}
        </div>
      </section>

      <section className="panel xl:col-span-7">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold text-ink">Predicted outcome</h2>
          <p className="mt-0.5 text-xs text-mist">Compared with the live situation (baseline)</p>
        </div>
        {!result ? (
          <Empty title={loading ? "Running the simulation…" : "No scenario run yet"}>
            Pick a quick scenario or set your own conditions, then press Predict.
          </Empty>
        ) : (
          <div className="space-y-6 p-5">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-line bg-soft/50 p-4">
                <div className="text-xs text-mist">Live peak (baseline)</div>
                <div className="mt-1 font-mono text-3xl font-semibold text-ink">{base != null ? base.toFixed(0) : "—"}</div>
                <div className="mt-2">{base != null && <RiskBadge band={bandOfScore(base)} size="sm" />}</div>
              </div>
              <div className={clsx("rounded-xl border p-4", peak != null ? BAND_META[bandOfScore(peak)].tint : "bg-soft/50", peak != null ? BAND_META[bandOfScore(peak)].border : "border-line")}>
                <div className="text-xs text-mist">Predicted peak</div>
                <div className={clsx("mt-1 font-mono text-3xl font-semibold", peak != null ? BAND_META[bandOfScore(peak)].text : "text-ink")}>
                  {peak != null ? peak.toFixed(0) : "—"}
                </div>
                <div className="mt-2">{peak != null && <RiskBadge band={bandOfScore(peak)} size="sm" />}</div>
              </div>
              <div className="rounded-xl border border-line bg-soft/50 p-4">
                <div className="text-xs text-mist">Change</div>
                <div className={clsx("mt-1 font-mono text-3xl font-semibold", rising ? "text-signal-orange" : "text-signal-green")}>
                  {typeof delta === "number" ? `${delta > 0 ? "+" : ""}${delta.toFixed(1)}` : "—"}
                </div>
                <div className="mt-2 text-xs text-mist">{rising ? "risk goes up" : "no increase"}</div>
              </div>
            </div>

            {result.narrative && <p className="text-sm leading-relaxed text-ink">{result.narrative}</p>}

            {(result.zone_risks || []).length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink">Zone by zone</h3>
                <div className="overflow-hidden rounded-xl border border-line">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Zone</th>
                        <th className="text-right">If nothing changes</th>
                        <th>Predicted risk</th>
                        <th className="text-right">Density /m²</th>
                        <th>Exits in use</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(result.zone_risks || []).map((z) => (
                        <tr key={z.zone_code}>
                          <td className="font-semibold text-ink">Zone {z.zone_code}</td>
                          <td className="text-right font-mono text-mist">{typeof z.before === "number" ? z.before.toFixed(0) : "—"}</td>
                          <td>
                            <RiskBadge band={toBand(z.band) === "none" ? bandOfScore(z.dcrs) : z.band} score={z.dcrs} size="sm" />
                          </td>
                          <td className="text-right font-mono">{z.forecast_density != null ? Number(z.forecast_density).toFixed(2) : z.density != null ? Number(z.density).toFixed(2) : "—"}</td>
                          <td className="text-xs text-mist">{(z.exits_effective || []).join(", ") || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {(result.congested_zones || []).length > 0 && (
                  <p className="mt-2 text-xs text-mist">Congested: {(result.congested_zones || []).map((c) => `Zone ${c}`).join(", ")}</p>
                )}
              </div>
            )}

            {(result.options || []).length > 0 && (
              <div>
                <h3 className="text-sm font-semibold text-ink">What to do: each response tested</h3>
                <p className="mb-2 mt-0.5 text-xs text-mist">
                  The scenario was simulated again with each response. Lowest resulting risk first.
                </p>
                <ol className="space-y-2">
                  {(result.options || []).map((o, i) => {
                    const band = toBand(o.band) === "none" ? bandOfScore(o.peak) : toBand(o.band);
                    const drop = peak != null ? peak - o.peak : null;
                    return (
                      <li
                        key={o.title}
                        className={clsx(
                          "flex flex-wrap items-center justify-between gap-3 rounded-lg border px-3 py-2.5 text-sm",
                          i === 0 ? "border-accent bg-accent-soft" : "border-line bg-soft/40",
                        )}
                      >
                        <span className="min-w-0 text-ink">
                          <span className="mr-1.5 font-mono text-xs text-mist">{i + 1}.</span>
                          {o.title}
                          {i === 0 && <span className="ml-2 text-xs font-semibold text-accent">Best option</span>}
                        </span>
                        <span className="flex shrink-0 items-center gap-2 text-xs text-mist">
                          highest risk Zone {o.zone}
                          <RiskBadge band={band} score={o.peak} size="sm" />
                          {drop != null && drop > 0.05 && <span className="font-mono text-signal-green">−{drop.toFixed(1)}</span>}
                        </span>
                      </li>
                    );
                  })}
                </ol>
              </div>
            )}

            {(result.recommended_actions || []).length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink">Recommended actions for this scenario</h3>
                <ol className="space-y-2">
                  {(result.recommended_actions || []).slice(0, 6).map((a, i) => (
                    <li key={`${a.action_type}-${i}`} className="flex items-start justify-between gap-3 rounded-lg border border-line bg-soft/40 px-3 py-2.5 text-sm text-ink">
                      <span>
                        <span className="mr-1.5 font-mono text-xs text-mist">{i + 1}.</span>
                        {a.title}
                      </span>
                      {typeof a.confidence === "number" && (
                        <span className="shrink-0 text-xs text-mist" title="Trigger strength: how far the readings are past this action's threshold. 50% = just at the threshold.">
                          <b className="font-mono text-ink">{Math.round(a.confidence * 100)}%</b> match
                        </span>
                      )}
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
