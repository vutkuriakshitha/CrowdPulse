"use client";

import { useConsole } from "@/components/console/ConsoleProvider";
import { WhatIfPanel } from "@/components/simulation/WhatIfPanel";

export default function SimulationPage() {
  const { venue, snap } = useConsole();
  return <WhatIfPanel venue={venue} zones={snap?.zones || []} />;
}
