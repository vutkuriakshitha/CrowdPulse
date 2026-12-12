export type NavItem = { href: string; label: string; icon: string; title: string; description: string };
export type NavGroup = { label: string; items: NavItem[] };

export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Operations",
    items: [
      { href: "/", label: "Overview", icon: "overview", title: "Overview", description: "Real-time crowd monitoring, venue intelligence and safety operations" },
      { href: "/detection", label: "Detection Proof", icon: "detection", title: "Detection Proof", description: "Computer-vision evidence behind every count and risk score" },
    ],
  },
  {
    label: "Safety & Planning",
    items: [
      { href: "/risk", label: "Risk & Decisions", icon: "risk", title: "Risk & Decisions", description: "Why each zone scores what it does, and what to do about it" },
      { href: "/upload", label: "Video Upload", icon: "upload", title: "Video Upload", description: "Ingest CCTV clips and run the analysis pipeline" },
      { href: "/simulation", label: "What-If Simulation", icon: "simulation", title: "What-If Simulation", description: "Predict the next minutes from the analysed video: more arrivals, held entries or closed exits" },
    ],
  },
  {
    label: "Insights",
    items: [
      { href: "/analytics", label: "Analytics & Hotspots", icon: "analytics", title: "Analytics & Hotspots", description: "Density, risk and people-count trends with hotspot ranking" },
      { href: "/reports", label: "Incident Reports", icon: "reports", title: "Incident Reports", description: "After-action reports built from the live twin and decision log" },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/settings", label: "Settings", icon: "settings", title: "Settings", description: "Your profile, venue zones and cameras" },
    ],
  },
];

export const ALL_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export function findNav(pathname: string): { item: NavItem; group: string } | null {
  for (const g of NAV_GROUPS) {
    for (const item of g.items) {
      const hit = item.href === "/" ? pathname === "/" : pathname === item.href || pathname.startsWith(item.href + "/");
      if (hit) return { item, group: g.label };
    }
  }
  return null;
}
