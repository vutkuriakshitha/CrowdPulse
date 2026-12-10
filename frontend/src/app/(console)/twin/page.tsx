"use client";

import { useEffect, useState } from "react";
import clsx from "clsx";
import { useConsole } from "@/components/console/ConsoleProvider";
import { Empty, RiskBadge, Section, Skeleton } from "@/components/console/ui";
import { ZoneDetailPanel } from "@/components/console/ZoneDetailPanel";
import { DigitalTwinMap, zoneBand } from "@/components/digital-twin/DigitalTwinMap";

export default function TwinPage() {
  const { snap, loading, peakZone, mapFlash, lastSync } = useConsole();
  const zones = snap?.zones || [];
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => {
    if (!sel && (peakZone || zones[0])) setSel(peakZone || zones[0]?.zone.code || null);
  }, [peakZone, sel, zones]);

  const selected = zones.find((z) => z.zone.code === sel) || null;

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      <Section
        title="Venue map"
        hint={lastSync ? `Updated ${new Date(lastSync).toLocaleTimeString()}` : "Connecting…"}
        className={clsx("xl:col-span-8", mapFlash && "map-flash-ring")}
      >
        {loading && !snap ? (
          <Skeleton className="h-[480px] w-full" />
        ) : zones.length ? (
          <DigitalTwinMap zones={zones} peakZoneCode={peakZone} heightClass="h-[min(60vh,540px)]" selectedCode={sel} onSelect={setSel} />
        ) : (
          <Empty title="No zones available">The venue has no zone layout yet.</Empty>
        )}
        {zones.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2" role="tablist" aria-label="Choose a zone">
            {zones.map((z) => (
              <button
                key={z.zone.id}
                type="button"
                role="tab"
                aria-selected={sel === z.zone.code}
                onClick={() => setSel(z.zone.code)}
                className={clsx(
                  "inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm transition-colors",
                  sel === z.zone.code ? "border-accent bg-accent-soft text-accent" : "border-line bg-panel text-ink hover:border-accent/50",
                )}
              >
                <span className="font-semibold">Zone {z.zone.code}</span>
                <RiskBadge band={zoneBand(z)} size="sm" />
              </button>
            ))}
          </div>
        )}
      </Section>

      <section className="xl:col-span-4">
        <ZoneDetailPanel zone={selected} />
      </section>
    </div>
  );
}
