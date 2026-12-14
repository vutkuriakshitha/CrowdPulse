"use client";

import { HotspotPanel } from "@/components/analytics/HotspotPanel";
import { TrendChart } from "@/components/analytics/TrendChart";

export default function AnalyticsPage() {
  return (
    <div className="fx-stagger space-y-6">
      <TrendChart height={340} />
      <HotspotPanel />
    </div>
  );
}
