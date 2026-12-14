"use client";

import { useEffect, useState } from "react";

import { THEME_KEY as KEY, Theme } from "@/components/console/theme";

/** Applies a theme to <html>. Light keeps "only light" so Chrome's forced dark mode can't invert it. */
export function applyTheme(t: Theme) {
  const el = document.documentElement;
  if (t === "dark") el.dataset.theme = "dark";
  else delete el.dataset.theme;
  el.style.colorScheme = t === "dark" ? "dark" : "only light";
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);

  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    const el = document.documentElement;
    el.classList.add("theme-switching");
    applyTheme(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* ignore */
    }
    setTheme(next);
    window.setTimeout(() => el.classList.remove("theme-switching"), 260);
  };

  const dark = theme === "dark";
  return (
    <button
      type="button"
      onClick={toggle}
      className="btn-ghost flex h-9 w-9 items-center justify-center !px-0"
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      aria-pressed={dark}
      title={dark ? "Dark mode is on. Switch to light" : "Light mode is on. Switch to dark"}
    >
      {dark ? (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      ) : (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z" />
        </svg>
      )}
    </button>
  );
}
