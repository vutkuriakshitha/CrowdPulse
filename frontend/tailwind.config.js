/** @type {import('tailwindcss').Config} */
// CrowdPulse uses ONE light theme. Every colour is a CSS variable (RGB triplet) defined in globals.css.
// There is deliberately no dark theme, no `darkMode` setting and no theme toggle.
const v = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;

module.exports = {
  content: ["./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: v("canvas"),
        panel: v("panel"),
        soft: v("soft"),
        line: v("line"),
        ink: v("ink"),
        mist: v("mist"),
        accent: v("accent"),
        "accent-soft": v("accent-soft"),
        "accent-2": v("accent-2"),
        "accent-3": v("accent-3"),
        "on-accent": v("on-accent"),
        signal: {
          green: v("green"),
          yellow: v("yellow"),
          orange: v("orange"),
          red: v("red"),
          none: v("none"),
        },
        tint: {
          green: v("green-tint"),
          yellow: v("yellow-tint"),
          orange: v("orange-tint"),
          red: v("red-tint"),
          none: v("none-tint"),
        },
      },
      fontFamily: {
        sans: ["Plus Jakarta Sans", "Segoe UI", "system-ui", "sans-serif"],
        display: ["Space Grotesk", "Plus Jakarta Sans", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "Consolas", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px rgb(30 27 75 / 0.04), 0 4px 16px -4px rgb(30 27 75 / 0.08)",
        pop: "0 16px 40px rgb(30 27 75 / 0.14), 0 2px 6px rgb(30 27 75 / 0.06)",
        glow: "0 10px 30px -10px rgb(var(--c-accent) / 0.55)",
      },
    },
  },
  plugins: [],
};
