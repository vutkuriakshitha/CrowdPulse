"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import clsx from "clsx";
import { ApiError, runWhatIf, TwinZoneCard, Venue, WhatIfResult, WhatIfScenario } from "@/services/api";
import { BAND_META, Empty, Notice, RiskBadge, bandOfScore, toBand } from "@/components/console/ui";

const HORIZONS = [5, 10];

/** Clear time for display: whole minutes are what a steward can act on. */
const fmtClear = (m: number | null | undefined, people?: number) =>
  m == null ? "—" : people === 0 ? "empty" : m < 1 ? "<1 min" : `${Math.round(m)} min`;

type Props = {
  venue: Venue | null;
  /** Live zone cards: which zones have measured data and how many people are in them now. */
  zones: TwinZoneCard[];
};

type Preset = { key: string; label: string; hint: string; scenario: Omit<WhatIfScenario, "horizon_minutes"> };

/**
 * What-if on the live twin. Every option on this page comes from the analysed video
 * (people, density, trend) or from the venue settings (zones, exits, widths, entry zones).
 * Gate options only appear when real exits are set for the venue.
 */
export function WhatIfPanel({ venue, zones }: Props) {
  const venueZones = venue?.zones || [];
  const exits = useMemo(() => Array.from(new Set(venueZones.flatMap((z) => z.exits || []))), [venueZones]);
  const entryZones = venueZones.filter((z) => z.is_ingress).map((z) => z.code);
  const measured = zones.filter((z) => z.monitored !== false && z.metrics && z.risk?.band !== "unmonitored");
  const busiest = [...measured].sort((a, b) => (b.metrics.count || 0) - (a.metrics.count || 0))[0];

  const [horizon, setHorizon] = useState(10);
  const [closed, setClosed] = useState<string[]>([]);
  const [extraPeople, setExtraPeople] = useState(0);
  const [extraZone, setExtraZone] = useState("");
  const [hold, setHold] = useState(false);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [ran, setRan] = useState<WhatIfScenario | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Quick scenarios are built from this venue and this video, never fixed names.
  const presets: Preset[] = [{ key: "trend", label: "Trend continues", hint: "No change, measured trend only", scenario: { name: "Trend continues" } }];
  if (busiest && busiest.metrics.count > 0) {
    presets.push({
      key: "double",
      label: `Crowd doubles in Zone ${busiest.zone.code}`,
      hint: `${busiest.metrics.count} more people arrive`,
      scenario: { name: `Crowd doubles in Zone ${busiest.zone.code}`, extra_people: busiest.metrics.count, extra_zone: busiest.zone.code },
    });
  }
  const busiestExit = busiest?.zone.exits?.[0] || exits[0];
  if (busiestExit) {
    presets.push({ key: "exit", label: `Close ${busiestExit}`, hint: "Exit blocked", scenario: { name: `Close ${busiestExit}`, close_exits: [busiestExit] } });
  }

  const run = async (sc: Omit<WhatIfScenario, "horizon_minutes">) => {
    const body: WhatIfScenario = { horizon_minutes: horizon, ...sc };
    setClosed(sc.close_exits || []);
    setExtraPeople(sc.extra_people || 0);
    setExtraZone(sc.extra_zone || "");
    setHold(!!sc.hold_ingress);
    setLoading(true);
    setError(null);
    try {
      setResult(await runWhatIf(body));
      setRan(body);
    } catch (e) {
      setResult(null);
      setError(e instanceof ApiError ? e.message : "Simulation API unavailable");
    } finally {
      setLoading(false);
    }
  };

  const custom = () =>
    run({
      name: "Custom scenario",
      close_exits: closed,
      extra_people: extraPeople > 0 ? extraPeople : 0,
      extra_zone: extraPeople > 0 ? extraZone || null : null,
      hold_ingress: hold,
    });

  const changedInput = !!ran && ((ran.close_exits || []).length > 0 || (ran.extra_people || 0) > 0 || !!ran.hold_ingress);
  // Show "if nothing changes" next to "with change" only when they actually differ: no repeated numbers.
  const changed = changedInput && (result?.zone_risks || []).some((z) => typeof z.before === "number" && Math.abs(z.before - z.dcrs) >= 0.5);
  const base = result?.baseline_peak_dcrs ?? null;
  const peak = result?.predicted_peak_dcrs ?? null;
  const delta = result?.dcrs_delta ?? 0;
  const hasWidths = (result?.zone_risks || []).some((z) => z.clear_min != null || z.clear_min_before != null);
  const closing = (ran?.close_exits || []).length > 0;
  const noData = measured.length === 0;

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      <section className="panel xl:col-span-5">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Build a scenario</h2>
          <p className="mt-0.5 text-xs text-mist">
            Starts from the people and trend measured in the analysed video, for {venue?.name || "this venue"}.
          </p>
        </div>
        <div className="space-y-5 p-5">
          {noData && <Notice tone="warning">No zone has measured data yet. Analyse a video first.</Notice>}

          <div>
            <div className="field-label">Quick scenarios</div>
            <div className="grid gap-2 sm:grid-cols-3">
              {presets.map((p) => (
                <button
                  key={p.key}
                  type="button"
                  onClick={() => run(p.scenario)}
                  disabled={loading || noData}
                  className="rounded-xl border border-line bg-panel px-3 py-2.5 text-left transition-colors hover:border-accent/60 hover:bg-accent-soft/40 disabled:opacity-50"
                >
                  <div className="text-sm font-semibold text-ink">{p.label}</div>
                  <div className="mt-0.5 text-xs text-mist">{p.hint}</div>
                </button>
              ))}
            </div>
          </div>

          <fieldset>
            <legend className="field-label">Close exits</legend>
            {exits.length ? (
              <div className="flex flex-wrap gap-x-5 gap-y-2">
                {exits.map((e) => (
                  <label key={e} className="flex items-center gap-2 text-sm text-ink">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-[rgb(var(--c-accent))]"
                      checked={closed.includes(e)}
                      onChange={(ev) => setClosed(ev.target.checked ? [...closed, e] : closed.filter((x) => x !== e))}
                    />
                    {e}
                  </label>
                ))}
              </div>
            ) : (
              <p className="text-sm text-mist">
                No exits are set for this venue, so exit scenarios are hidden. A video cannot show where gates are. If the
                place has gates, add them with their widths in <Link href="/settings" className="font-medium text-accent hover:underline">Settings</Link>.
              </p>
            )}
          </fieldset>

          <div className="grid grid-cols-[1fr_1fr] gap-3">
            <div>
              <label className="field-label" htmlFor="wi-extra">More people arrive</label>
              <input id="wi-extra" type="number" min={0} max={100000} step={10} className="field" value={extraPeople}
                onChange={(e) => setExtraPeople(Math.max(0, Number(e.target.value) || 0))} />
            </div>
            <div>
              <label className="field-label" htmlFor="wi-zone">Into zone</label>
              <select id="wi-zone" className="field" value={extraZone} onChange={(e) => setExtraZone(e.target.value)}>
                <option value="">Choose a zone</option>
                {venueZones.map((z) => (
                  <option key={z.code} value={z.code}>Zone {z.code} · {z.name}</option>
                ))}
              </select>
            </div>
          </div>

          {entryZones.length > 0 && (
            <label className="flex items-center gap-2.5 text-sm text-ink">
              <input type="checkbox" checked={hold} onChange={(e) => setHold(e.target.checked)} className="h-4 w-4 accent-[rgb(var(--c-accent))]" />
              Hold new entries at the entry {entryZones.length > 1 ? "zones" : "zone"} ({entryZones.map((c) => `Zone ${c}`).join(", ")})
            </label>
          )}

          <div>
            <label className="field-label" htmlFor="wi-h">Look ahead</label>
            <select id="wi-h" className="field" value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
              {HORIZONS.map((h) => (
                <option key={h} value={h}>{h} minutes</option>
              ))}
            </select>
          </div>

          <button type="button" onClick={custom} disabled={loading || noData || (extraPeople > 0 && !extraZone)} className="btn-primary w-full">
            {loading ? (<><span className="spinner spinner-on-accent" aria-hidden /> Predicting…</>) : `Predict the next ${horizon} minutes`}
          </button>
          {extraPeople > 0 && !extraZone && <p className="text-xs text-mist">Choose the zone the extra people arrive in.</p>}
          {error && <Notice tone="error">{error}</Notice>}
        </div>
      </section>

      <section className="panel xl:col-span-7">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Predicted outcome{ran ? `: ${ran.name}` : ""}</h2>
          <p className="mt-0.5 text-xs text-mist">Highest zone risk score (0-100) in {ran?.horizon_minutes ?? horizon} minutes</p>
        </div>
        {!result ? (
          <Empty title={loading ? "Running the prediction…" : "No scenario run yet"}>
            Pick a quick scenario or set your own, then press Predict.
          </Empty>
        ) : (
          <div className="space-y-6 p-5">
            <div className={clsx("grid gap-3", changed ? "sm:grid-cols-2" : "sm:grid-cols-1")}>
              {changed && base != null && (
                <div className="rounded-xl border border-line bg-soft/50 p-4">
                  <div className="text-xs text-mist">If nothing changes</div>
                  <div className="mt-1 font-display text-4xl font-semibold text-ink">{base.toFixed(0)}</div>
                  <div className="mt-2"><RiskBadge band={bandOfScore(base)} size="sm" /></div>
                </div>
              )}
              {peak != null && (
                <div className={clsx("rounded-xl border p-4", BAND_META[bandOfScore(peak)].tint, BAND_META[bandOfScore(peak)].border)}>
                  <div className="text-xs text-mist">{changed ? "With this change" : changedInput ? "Risk score (this change does not move it)" : "If the measured trend continues"}</div>
                  <div className={clsx("mt-1 font-display text-4xl font-semibold", BAND_META[bandOfScore(peak)].text)}>
                    {peak.toFixed(0)}
                    {changed && Math.abs(delta) >= 0.5 && (
                      <span className="ml-2 text-base font-medium">({delta > 0 ? "+" : "−"}{Math.abs(delta).toFixed(0)})</span>
                    )}
                  </div>
                  <div className="mt-2"><RiskBadge band={bandOfScore(peak)} size="sm" /></div>
                </div>
              )}
            </div>

            {changedInput && !changed && closing && (
              <p className="text-sm text-mist">
                Closing an exit does not add people, so the risk score stays the same. Its effect is on how long the zone takes to empty, shown
                {hasWidths ? " in the clear-time columns below." : " once exit widths are set in Settings."}
              </p>
            )}

            {(result.warnings || []).map((w) => (
              <Notice key={w} tone="warning">{w}</Notice>
            ))}

            {(result.zone_risks || []).length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink">Zone by zone</h3>
                <div className="overflow-x-auto rounded-xl border border-line">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Zone</th>
                        <th className="text-right">People now</th>
                        <th className="text-right">In {ran?.horizon_minutes} min</th>
                        {changed && <th className="text-right">Risk, no change</th>}
                        <th>{changed ? "Risk, with change" : "Risk"}</th>
                        {hasWidths && closing && <th className="text-right">Clear, all exits</th>}
                        {hasWidths && <th className="text-right">{closing ? "Clear, exits left" : "Time to clear"}</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {(result.zone_risks || []).map((z) => (
                        <tr key={z.zone_code}>
                          <td className="whitespace-nowrap font-semibold text-ink">Zone {z.zone_code}</td>
                          <td className="text-right font-mono">{z.people_now ?? "—"}</td>
                          <td className="text-right font-mono">{z.people_predicted ?? "—"}</td>
                          {changed && (
                            <td className="text-right font-mono text-mist">
                              {typeof z.before === "number" && Math.abs(z.before - z.dcrs) >= 0.5 ? z.before.toFixed(0) : <span className="font-sans text-xs">unchanged</span>}
                            </td>
                          )}
                          <td><RiskBadge band={toBand(z.band) === "none" ? bandOfScore(z.dcrs) : z.band} score={z.dcrs} size="sm" /></td>
                          {hasWidths && closing && <td className="whitespace-nowrap text-right text-mist">{fmtClear(z.clear_min_before, z.people_predicted)}</td>}
                          {hasWidths && (
                            <td className="whitespace-nowrap text-right">
                              {z.clear_min != null ? fmtClear(z.clear_min, z.people_predicted) : (z.exits_effective || []).length === 0 && closing ? "no exit" : "—"}
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {(result.options || []).length > 0 && (
              <div>
                <h3 className="text-sm font-semibold text-ink">What to do: each response tested</h3>
                <p className="mb-2 mt-0.5 text-xs text-mist">The same prediction was run again with each response. Lowest resulting risk first.</p>
                <ol className="space-y-2">
                  {(result.options || []).map((o, i) => {
                    const band = toBand(o.band) === "none" ? bandOfScore(o.peak) : toBand(o.band);
                    const drop = peak != null ? peak - o.peak : 0;
                    return (
                      <li key={o.title} className={clsx("flex flex-wrap items-center justify-between gap-3 rounded-lg border px-3 py-2.5 text-sm",
                        i === 0 && drop >= 0.5 ? "border-accent bg-accent-soft" : "border-line bg-soft/40")}>
                        <span className="min-w-0 text-ink">
                          <span className="mr-1.5 font-mono text-xs text-mist">{i + 1}.</span>
                          {o.title}
                        </span>
                        <span className="flex shrink-0 items-center gap-2 text-xs text-mist">
                          highest risk Zone {o.zone}
                          <RiskBadge band={band} score={o.peak} size="sm" />
                          {drop >= 0.5 ? <span className="font-mono text-signal-green">−{drop.toFixed(0)}</span> : <span>no improvement</span>}
                        </span>
                      </li>
                    );
                  })}
                </ol>
              </div>
            )}

            {(result.recommended_actions || []).length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink">Standard actions for zones at High or Critical</h3>
                <ul className="space-y-2">
                  {(result.recommended_actions || []).map((a, i) => (
                    <li key={`${a.action_type}-${i}`} className="rounded-lg border border-line bg-soft/40 px-3 py-2.5 text-sm text-ink">{a.title}</li>
                  ))}
                </ul>
              </div>
            )}

            <details className="rounded-xl border border-line bg-soft/40 px-4 py-3 text-xs text-mist">
              <summary className="cursor-pointer text-sm font-medium text-ink">How this is predicted</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                <li>Starts from the people, density and trend measured in the analysed video, per zone.</li>
                <li>The measured trend continues, weakening by 20% each minute (a short clip&apos;s trend is not projected at full strength).</li>
                <li>Above 3.5 people/m², 5% of the excess moves into neighbouring zones each minute.</li>
                <li>&quot;More people arrive&quot; adds exactly that many people, evenly over the look-ahead.</li>
                <li>&quot;Hold new entries&quot; stops any measured rise in the entry zones.</li>
                <li>A closed exit reduces how fast people can leave that zone in proportion to the exits lost. Clear time uses the UK Green Guide planning rate of 82 people per metre of exit width per minute, and is shown only when widths are set.</li>
                <li>The risk score is the DCRS formula with hand-set weights, not a trained model.</li>
              </ul>
            </details>
          </div>
        )}
      </section>
    </div>
  );
}
