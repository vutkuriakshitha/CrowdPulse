"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import clsx from "clsx";
import { useConsole } from "@/components/console/ConsoleProvider";
import { Icon } from "@/components/console/icons";
import { BAND_META, Kpi, RiskBadge, Section, Skeleton, bandOfScore } from "@/components/console/ui";
import { ZoneRankList } from "@/components/console/ZoneRankList";
import { ZoneDetailPanel } from "@/components/console/ZoneDetailPanel";
import { DigitalTwinMap } from "@/components/digital-twin/DigitalTwinMap";
import { DecisionQueue } from "@/components/risk/DecisionQueue";
import { DetectionProofPlayer } from "@/components/cameras/DetectionProofPlayer";
import { TrendChart } from "@/components/analytics/TrendChart";
import { Donut } from "@/components/overview/Donut";
import { PipelineSteps, Step } from "@/components/overview/PipelineSteps";
import { RecentActivity } from "@/components/overview/RecentActivity";

// Brand hues only (blue, ocean blue, cyan, grey): risk colours stay reserved for risk bands.
const SHADES = ["rgb(var(--c-accent))", "rgb(var(--c-accent-2))", "rgb(var(--c-accent-4))", "rgb(var(--c-mist) / 0.45)"];

/** One sentence that tells the operator the state of the venue right now. */
function StatusBanner() {
  const { snap, maxRisk, peakZone, monitoredCount, openAlerts, loading } = useConsole();
  const total = snap?.zones?.length ?? 0;

  if (loading && !snap) return <Skeleton className="h-[76px] w-full rounded-lg" />;

  const band = monitoredCount ? bandOfScore(maxRisk) : "none";
  const m = BAND_META[band];
  let headline: string;
  if (!monitoredCount) headline = "No zone is being monitored yet";
  else if (band === "red") headline = `Critical crowd risk in Zone ${peakZone}`;
  else if (band === "orange") headline = `High crowd risk in Zone ${peakZone}`;
  else if (band === "yellow") headline = `Crowding is elevated in Zone ${peakZone}`;
  else headline = "All monitored zones are at normal levels";

  const detail = !monitoredCount
    ? "Upload a CCTV clip to start measuring density and risk."
    : `${monitoredCount} of ${total} zones have live data. ${
        openAlerts ? `${openAlerts} alert${openAlerts > 1 ? "s" : ""} need a decision.` : "No decisions are waiting."
      }`;

  return (
    <section className="panel status-hero flex flex-wrap items-center justify-between gap-4 px-5 py-4">
      <svg className="status-hero-line pointer-events-none absolute right-40 top-1/2 h-24 w-[420px] -translate-y-1/2 text-white/15" viewBox="0 0 420 100" fill="none" aria-hidden>
        <path d="M0 58h150l14-30 22 62 24-84 24 86 18-52 12 18h156" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="relative flex min-w-0 items-center gap-4">
        <div className={clsx("relative hidden h-10 w-10 shrink-0 items-center justify-center rounded-lg sm:flex", m.tint, m.text)}>
          {band !== "none" && band !== "green" && <span className="ring-current absolute inset-0 rounded-lg" aria-hidden />}
          <Icon name={band === "red" || band === "orange" ? "alert" : "risk"} size={20} />
        </div>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[15px] font-semibold text-ink">{headline}</h2>
            {band !== "none" && <RiskBadge band={band} size="sm" />}
          </div>
          <p className="mt-0.5 text-[13px] text-mist">{detail}</p>
        </div>
      </div>
      <div className="relative flex flex-wrap items-center gap-2">
        {openAlerts > 0 && (
          <Link href="/risk" className="btn-primary">
            Review {openAlerts} alert{openAlerts > 1 ? "s" : ""}
          </Link>
        )}
        <Link href="/upload" className={openAlerts > 0 ? "btn-outline" : "btn-primary"}>
          <Icon name="upload" size={15} /> Analyse a video
        </Link>
      </div>
    </section>
  );
}

export default function OverviewPage() {
  const { snap, loading, peakZone, maxRisk, monitoredCount, peopleInView, openAlerts, mapFlash, proof, bands, onAlertAcked } =
    useConsole();
  const zones = snap?.zones ?? [];
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => {
    if (!sel && peakZone) setSel(peakZone);
  }, [peakZone, sel]);
  const selected = zones.find((z) => z.zone.code === sel) || null;
  const peakBand = monitoredCount ? bandOfScore(maxRisk) : "none";
  const pendingAlerts = (snap?.alerts ?? []).filter((a) =>
    (a.actions || []).some((x) => (x.status || "pending").toLowerCase() === "pending"),
  );
  const alerts = snap?.alerts ?? [];

  const steps: Step[] = [
    { title: "Footage", note: proof ? "Clip received" : "Waiting for a clip", state: proof ? "done" : "current" },
    { title: "Detection", note: proof ? "People counted" : "Not started", state: proof ? "done" : "waiting" },
    { title: "Risk scoring", note: monitoredCount ? "Zones scored" : "No live scores", state: monitoredCount ? "done" : "waiting" },
    {
      title: "Decision",
      note: openAlerts ? `${openAlerts} waiting for you` : monitoredCount ? "Nothing pending" : "Not started",
      state: openAlerts ? "current" : monitoredCount ? "done" : "waiting",
    },
  ];
  const peopleSlices = [...zones]
    .sort((a, b) => a.zone.code.localeCompare(b.zone.code))
    .map((z, i) => ({ label: z.zone.name, value: z.metrics.count || 0, color: SHADES[i % SHADES.length] }));
  const actions = alerts.flatMap((a) => a.actions || []);
  const countOf = (st: string) => actions.filter((x) => (x.status || "pending").toLowerCase() === st).length;
  const actionSlices = [
    { label: "Waiting", value: countOf("pending"), color: SHADES[3] },
    { label: "Accepted", value: countOf("accepted") + countOf("executed"), color: SHADES[0] },
    { label: "Dismissed", value: countOf("dismissed"), color: SHADES[2] },
  ];

  return (
    <div className="fx-stagger space-y-6">
      <StatusBanner />

      <Section title="Analysis progress" hint="From camera footage to your decision">
        <PipelineSteps steps={steps} />
      </Section>

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-3" aria-label="Key figures">
        <Kpi
          featured
          label={proof ? "People in the analysed video" : "People in monitored zones"}
          value={loading && !snap ? "—" : peopleInView.toLocaleString()}
          sub={
            proof
              ? `most seen at once${proof.filename ? ` in ${proof.filename}` : ""}`
              : monitoredCount
                ? `across ${monitoredCount} zone${monitoredCount > 1 ? "s" : ""}`
                : "no zone analysed yet"
          }
          icon={<Icon name="users" size={16} />}
        />
        <Kpi
          label="Highest risk score"
          value={monitoredCount ? Math.round(maxRisk) : "—"}
          tone={peakBand}
          sub={monitoredCount ? <RiskBadge band={peakBand} size="sm" /> : "out of 100"}
          icon={<Icon name="gauge" size={16} />}
        />
        <Kpi
          label="Decisions waiting"
          value={openAlerts}
          tone={openAlerts ? "orange" : undefined}
          sub={openAlerts ? "alerts with pending actions" : "queue is clear"}
          icon={<Icon name="bell" size={16} />}
        />
      </section>

      <section className="grid gap-6 xl:grid-cols-12">
        <div className={clsx("panel p-5 xl:col-span-8", mapFlash && "map-flash-ring")}>
          <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-[15px] font-semibold text-ink"><span className="title-tick" aria-hidden />Live venue map</h2>
              <p className="mt-0.5 text-xs text-mist">Each zone shows its risk band, score and people count. Click a zone for details.</p>
            </div>
          </div>
          {loading && !snap ? (
            <Skeleton className="h-[380px] w-full" />
          ) : (
            <DigitalTwinMap zones={zones} peakZoneCode={peakZone} selectedCode={sel} onSelect={setSel} />
          )}
        </div>
        <div className="xl:col-span-4">
          <ZoneRankList zones={zones} selectedCode={sel} onSelect={setSel} />
        </div>
      </section>

      <section className="grid gap-6 xl:grid-cols-12">
        <div className="xl:col-span-5">
          <ZoneDetailPanel zone={selected} />
        </div>
        <div className="xl:col-span-7">
          <DecisionQueue alerts={pendingAlerts} onAcked={onAlertAcked} limit={2} compact />
          {pendingAlerts.length > 2 && (
            <div className="mt-3 text-right">
              <Link href="/risk" className="text-sm font-medium text-accent hover:underline">
                See all {pendingAlerts.length} alerts →
              </Link>
            </div>
          )}
        </div>
      </section>

      <section className="grid gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <DetectionProofPlayer
            videoId={proof?.videoId}
            annotatedUrl={proof?.annotatedUrl}
            previewUrl={proof?.previewUrl}
            maxCount={proof?.maxCount}
            uniqueTracks={proof?.uniqueTracks}
            filename={proof?.filename}
          />
        </div>
        <div className="xl:col-span-5">
          <TrendChart />
        </div>
      </section>

      <section className="grid gap-6 xl:grid-cols-12">
        <Section title="Where people are" hint="Where the people were at the busiest moment of the video" className="xl:col-span-4">
          <Donut slices={peopleSlices} total={peopleInView.toLocaleString()} caption="people" />
        </Section>
        <Section title="Action status" hint="Recommended actions on current alerts" className="xl:col-span-3">
          <Donut slices={actionSlices} total={actions.length} caption="actions" legendValue={(sl) => sl.value} />
        </Section>
        <Section title="Recent activity" hint="Latest uploads and decisions" className="xl:col-span-5" flush>
          <RecentActivity alerts={alerts} />
        </Section>
      </section>

      <p className="pb-2 text-center text-xs text-mist">
        Bands: {(["green", "yellow", "orange", "red"] as const).map((b) => `${BAND_META[b].label} ${BAND_META[b].range}`).join(" · ")}
        {bands.none ? ` · ${bands.none} zone${bands.none > 1 ? "s" : ""} with no data` : ""}
      </p>
    </div>
  );
}
