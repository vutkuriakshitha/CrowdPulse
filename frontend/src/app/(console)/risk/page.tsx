"use client";

import { useConsole } from "@/components/console/ConsoleProvider";
import { RiskLegend } from "@/components/console/ui";
import { useState } from "react";
import { DecisionLog } from "@/components/risk/DecisionLog";
import { DecisionQueue } from "@/components/risk/DecisionQueue";
import { RiskCards } from "@/components/risk/RiskCards";

export default function RiskPage() {
  const { snap, onAlertAcked, bands } = useConsole();
  const [logKey, setLogKey] = useState(0);
  return (
    <div className="fx-stagger space-y-6">
      <div className="panel flex flex-wrap items-center justify-between gap-3 px-5 py-3">
        <p className="text-sm text-mist">Risk score bands used across CrowdPulse:</p>
        <RiskLegend counts={bands} />
      </div>
      <div className="grid gap-6 xl:grid-cols-12">
        <section className="xl:col-span-7">
          <RiskCards zones={snap?.zones || []} limit={99} />
        </section>
        <section className="xl:col-span-5 xl:sticky xl:top-24 xl:self-start">
          <DecisionQueue
            alerts={snap?.alerts || []}
            onAcked={(...args: Parameters<typeof onAlertAcked>) => {
              onAlertAcked(...args);
              setLogKey((k) => k + 1);
            }}
          />
        </section>
      </div>
      <DecisionLog refreshKey={logKey} />
    </div>
  );
}
