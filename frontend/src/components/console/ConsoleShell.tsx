"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/console/icons";
import { useConsole } from "@/components/console/ConsoleProvider";
import { NAV_GROUPS, findNav } from "@/components/console/nav";
import { RiskBadge } from "@/components/console/ui";
import { UserMenu, useOutside } from "@/components/console/UserMenu";
import { ThemeToggle } from "@/components/console/ThemeToggle";

function useAgo(ts: number | null) {
  const [, tick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, []);
  if (!ts) return null;
  return Math.max(0, Math.round((Date.now() - ts) / 1000));
}

function Brand({ collapsed }: { collapsed: boolean }) {
  return (
    <div className={clsx("flex h-14 items-center gap-2.5 border-b border-line px-4", collapsed && "justify-center px-2")}>
      <div className="bg-brand flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-on-accent shadow-glow">
        <svg width="18" height="13" viewBox="0 0 48 34" fill="none" aria-hidden>
          <path d="M2 19H9l4-11 6 22 6-27 6 28 5-19 3 7h7" stroke="currentColor" strokeWidth="3.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      {!collapsed && (
        <div className="min-w-0 leading-tight">
          <div className="text-[15px] font-semibold tracking-tight text-ink">CrowdPulse</div>
          <div className="truncate text-[11px] text-mist">Crowd safety control room</div>
        </div>
      )}
    </div>
  );
}

function NavList({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { openAlerts } = useConsole();
  const current = findNav(pathname)?.item.href;
  return (
    <nav className="flex-1 overflow-y-auto px-3 pb-3 pt-1" aria-label="Primary">
      {NAV_GROUPS.map((g) => (
        <div key={g.label}>
          {!collapsed ? (
            <div className="nav-group-label">{g.label}</div>
          ) : (
            <div className="mx-2 mb-2 border-t border-line" />
          )}
          <div className="space-y-0.5">
            {g.items.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                onClick={onNavigate}
                title={collapsed ? n.label : undefined}
                aria-label={collapsed ? n.label : undefined}
                aria-current={current === n.href ? "page" : undefined}
                className={clsx("nav-link", collapsed && "justify-center px-0")}
              >
                <Icon name={n.icon} size={16} />
                {!collapsed && <span className="flex-1 truncate">{n.label}</span>}
                {n.href === "/risk" && openAlerts > 0 && !collapsed && (
                  <span className="rounded-full bg-signal-red px-1.5 py-px text-[11px] font-semibold text-white" aria-label={`${openAlerts} open alerts`}>
                    {openAlerts}
                  </span>
                )}
              </Link>
            ))}
          </div>
        </div>
      ))}
    </nav>
  );
}

function Notifications() {
  const { snap, openAlerts } = useConsole();
  const [open, setOpen] = useState(false);
  const ref = useOutside<HTMLDivElement>(() => setOpen(false));
  const pending = (snap?.alerts || []).filter((a) =>
    (a.actions || []).some((x) => (x.status || "pending").toLowerCase() === "pending"),
  );
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label={`Notifications${openAlerts ? `, ${openAlerts} open` : ""}`}
        aria-expanded={open}
        className="btn-ghost relative flex h-9 w-9 items-center justify-center !px-0"
      >
        <Icon name="bell" size={16} />
        {openAlerts > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-signal-red px-1 font-mono text-[9px] font-semibold text-white">
            {openAlerts}
          </span>
        )}
      </button>
      {open && (
        <div className="menu-pop absolute right-0 top-full z-40 mt-2 w-80 max-w-[calc(100vw-2rem)] p-1.5">
          <div className="px-3 py-2 text-sm font-semibold text-ink">Open alerts</div>
          {pending.length === 0 ? (
            <p className="px-3 pb-3 text-sm text-mist">No alerts awaiting a decision.</p>
          ) : (
            <ul className="max-h-72 overflow-y-auto">
              {pending.slice(0, 8).map((a) => (
                <li key={a.id}>
                  <Link
                    href="/risk"
                    onClick={() => setOpen(false)}
                    className="flex items-start gap-3 rounded-md px-3 py-2 hover:bg-soft"
                  >
                    <span className="mt-0.5 font-mono text-xs font-semibold text-ink">{a.zone_code}</span>
                    <span className="min-w-0 flex-1 text-sm text-ink">
                      <span className="block truncate">{a.actions?.[0]?.title || "Review zone"}</span>
                      <span className="mt-1 block"><RiskBadge band={a.band} score={a.dcrs} size="sm" /></span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function ConsoleShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, venue, health, error, lastSync } = useConsole();
  const ago = useAgo(lastSync);
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);

  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem("cp-nav-collapsed") === "1");
    } catch {
      /* ignore */
    }
  }, []);
  useEffect(() => setDrawer(false), [pathname]);

  const toggleCollapse = () => {
    setCollapsed((c) => {
      try {
        localStorage.setItem("cp-nav-collapsed", c ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !c;
    });
  };

  const found = findNav(pathname);
  const apiOk = !!health && (health.status === "ok" || health.status === "degraded");
  const stale = ago !== null && ago > 20;
  const live = apiOk && !stale && !error;

  return (
    <div className="app-shell min-h-screen bg-canvas md:flex">
      {/* ── desktop sidebar ── */}
      <aside
        className={clsx(
          "nav-rail hidden shrink-0 flex-col transition-[width] duration-200 md:sticky md:top-0 md:flex md:h-screen",
          collapsed ? "w-[64px]" : "w-60",
        )}
      >
        <Brand collapsed={collapsed} />
        <NavList collapsed={collapsed} />
        <div className="space-y-1 border-t border-line p-3">
          <button
            type="button"
            onClick={toggleCollapse}
            className={clsx("btn-ghost flex w-full items-center gap-2", collapsed ? "justify-center" : "justify-start")}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <Icon name="collapse" size={15} />
            {!collapsed && <span>Collapse</span>}
          </button>
          <UserMenu user={user} variant="card" collapsed={collapsed} />
        </div>
      </aside>

      {/* ── mobile drawer ── */}
      {drawer && (
        <div className="fixed inset-0 z-50 md:hidden">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-canvas/80 backdrop-blur-sm" onClick={() => setDrawer(false)} />
          <aside className="nav-rail absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col shadow-pop">
            <div className="flex items-center justify-between pr-3">
              <Brand collapsed={false} />
              <button type="button" onClick={() => setDrawer(false)} className="btn-ghost !px-2" aria-label="Close menu">
                <Icon name="close" size={16} />
              </button>
            </div>
            <NavList collapsed={false} onNavigate={() => setDrawer(false)} />
            <div className="border-t border-line p-3">
              <UserMenu user={user} variant="card" />
            </div>
          </aside>
        </div>
      )}

      <div className="app-sheet min-w-0 flex-1">
        {/* ── header ── */}
        <header className="topbar sticky top-0 z-30">
          <div className="flex h-14 items-center gap-3 px-4 md:px-8">
            <button type="button" onClick={() => setDrawer(true)} className="btn-ghost !px-2 md:hidden" aria-label="Open menu">
              <Icon name="menu" size={18} />
            </button>

            <nav className="min-w-0 flex-1 truncate text-[13px] text-mist" aria-label="Breadcrumb">
              <span className="hidden sm:inline">{found?.group || "Console"}</span>
              <span className="mx-2 hidden text-line sm:inline">/</span>
              <span className="font-medium text-ink">{found?.item.label || "Page"}</span>
            </nav>

            <div className="flex items-center gap-2">
              <div
                className="hidden h-8 items-center gap-2 rounded-lg border border-line bg-panel px-2.5 text-[13px] text-ink shadow-card lg:flex"
                title="Active venue"
              >
                <Icon name="pin" size={14} className="text-mist" />
                <span className="max-w-[220px] truncate font-medium">{venue?.name || "Loading venue…"}</span>
              </div>
              <span
                className="hidden h-8 items-center gap-2 rounded-lg border border-line bg-panel px-2.5 text-[13px] shadow-card sm:inline-flex"
                title={`${live ? "Receiving live data" : "Data is stale or the backend is unreachable"} · API ${apiOk ? "online" : "offline"}`}
              >
                <span className={clsx("h-2 w-2 rounded-full", live ? "live-dot" : apiOk ? "bg-signal-orange" : "bg-signal-red")} />
                <span className="font-medium text-ink">{live ? "Live" : !apiOk ? "API offline" : ago === null ? "Connecting" : "Stale"}</span>
                {ago !== null && <span className="tabular-nums text-mist">{ago}s ago</span>}
              </span>
              <span className="mx-1 hidden h-5 w-px bg-line sm:block" aria-hidden />
              <ThemeToggle />
              <Notifications />
              <UserMenu user={user} variant="avatar" />
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1400px] px-4 py-6 md:px-8 md:py-7">
          {error && (
            <p role="alert" className="mb-5 rounded-lg border border-signal-orange/30 bg-tint-orange px-4 py-3 text-sm text-signal-orange">
              {error}
            </p>
          )}
          {found && (
            <div key={found.item.href} className="fx-enter mb-6">
              <h1 className="text-2xl font-semibold tracking-tight text-ink">{found.item.title}</h1>
              <p className="mt-1 text-sm text-mist">{found.item.description}</p>
            </div>
          )}
          <div className="fx-enter">{children}</div>
        </main>
      </div>
    </div>
  );
}
