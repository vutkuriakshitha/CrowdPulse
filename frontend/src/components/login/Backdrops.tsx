"use client";

import { useEffect, useRef } from "react";
import { CrowdField } from "@/components/login/CrowdField";

/**
 * Animated backgrounds for the sign-in page. All are decorative (no data), light theme,
 * use the brand colours from globals.css and stop moving with "reduce motion".
 */
export type BackdropKind = "crowd" | "aurora" | "radar" | "waves";
export const BACKDROPS: BackdropKind[] = ["crowd", "aurora", "radar", "waves"];

function rgb(name: string, fb: number[]) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim().split(/\s+/).map(Number);
  return v.length === 3 && v.every(Number.isFinite) ? v : fb;
}
const rgba = (c: number[], a: number) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;

type Draw = (ctx: CanvasRenderingContext2D, w: number, h: number, t: number, mouse: { x: number; y: number }) => void;

function useCanvas(make: () => Draw) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const draw = make();
    const mouse = { x: -9999, y: -9999 };
    let w = 0;
    let h = 0;
    let raf = 0;
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const loop = (now: number) => {
      ctx.clearRect(0, 0, w, h);
      draw(ctx, w, h, now / 1000, mouse);
      if (!reduce) raf = requestAnimationFrame(loop);
    };
    const move = (e: PointerEvent) => {
      const b = canvas.getBoundingClientRect();
      mouse.x = e.clientX - b.left;
      mouse.y = e.clientY - b.top;
    };
    resize();
    raf = requestAnimationFrame(loop);
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", move);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", move);
    };
  }, [make]);
  return ref;
}

/** 2. Aurora: large soft colour clouds that drift and breathe, and lean toward the pointer. */
const makeAurora = (): Draw => {
  const A = rgb("--c-accent", [79, 70, 229]);
  const B = rgb("--c-accent-2", [124, 58, 237]);
  const C = rgb("--c-accent-3", [14, 165, 233]);
  const D = rgb("--c-accent-4", [192, 38, 211]);
  const blobs = [
    { c: A, fx: 0.13, fy: 0.17, px: 0.25, py: 0.3, r: 0.42 },
    { c: B, fx: 0.11, fy: 0.09, px: 0.75, py: 0.25, r: 0.38 },
    { c: C, fx: 0.07, fy: 0.15, px: 0.35, py: 0.8, r: 0.4 },
    { c: D, fx: 0.09, fy: 0.12, px: 0.85, py: 0.75, r: 0.34 },
    { c: A, fx: 0.05, fy: 0.08, px: 0.55, py: 0.55, r: 0.3 },
  ];
  return (ctx, w, h, t, m) => {
    const s = Math.max(w, h);
    ctx.globalCompositeOperation = "multiply";
    blobs.forEach((b, i) => {
      let x = (b.px + Math.sin(t * b.fx * 2 + i) * 0.18) * w;
      let y = (b.py + Math.cos(t * b.fy * 2 + i * 1.7) * 0.16) * h;
      if (m.x > -999) {
        x += (m.x - x) * 0.06;
        y += (m.y - y) * 0.06;
      }
      const r = b.r * s * (0.9 + Math.sin(t * 0.6 + i) * 0.1);
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, rgba(b.c, 0.32));
      g.addColorStop(0.55, rgba(b.c, 0.12));
      g.addColorStop(1, rgba(b.c, 0));
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);
    });
    ctx.globalCompositeOperation = "source-over";
    // fine grain of dots on top, like a crowd seen from far above
    ctx.fillStyle = rgba(A, 0.18);
    for (let y = 12; y < h; y += 22)
      for (let x = 12 + ((y / 22) % 2) * 11; x < w; x += 22) {
        const k = Math.sin(x * 0.01 + t) * Math.cos(y * 0.012 - t * 0.8);
        ctx.beginPath();
        ctx.arc(x, y, 1 + Math.max(0, k) * 1.6, 0, Math.PI * 2);
        ctx.fill();
      }
  };
};

/** 3. Radar: a control-room scanner. A sweep turns over a field of people; each lights up as it passes. */
const makeRadar = (): Draw => {
  const A = rgb("--c-accent", [79, 70, 229]);
  const B = rgb("--c-accent-2", [124, 58, 237]);
  const D = rgb("--c-accent-4", [192, 38, 211]);
  const pts = Array.from({ length: 260 }, () => {
    // people cluster in a few groups, like a real venue
    const g = Math.floor(Math.random() * 5);
    const ang = Math.random() * Math.PI * 2;
    const rad = Math.pow(Math.random(), 0.7) * (0.1 + g * 0.02);
    return { gx: [0.3, 0.62, 0.8, 0.45, 0.15][g], gy: [0.35, 0.3, 0.7, 0.75, 0.7][g], a: ang, r: rad, s: Math.random() };
  });
  return (ctx, w, h, t) => {
    const cx = w * 0.62;
    const cy = h * 0.52;
    const R = Math.hypot(w, h) * 0.6;
    ctx.lineWidth = 1;
    for (let i = 1; i <= 8; i++) {
      ctx.strokeStyle = rgba(A, 0.1);
      ctx.beginPath();
      ctx.arc(cx, cy, (R / 8) * i, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.strokeStyle = rgba(A, 0.08);
    for (let k = 0; k < 12; k++) {
      const a = (k / 12) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(a) * R, cy + Math.sin(a) * R);
      ctx.stroke();
    }
    const sweep = (t * 0.9) % (Math.PI * 2);
    const cone = ctx.createConicGradient ? ctx.createConicGradient(sweep - 0.9, cx, cy) : null;
    if (cone) {
      cone.addColorStop(0, rgba(B, 0));
      cone.addColorStop(0.14, rgba(B, 0.22));
      cone.addColorStop(0.1433, rgba(B, 0));
      cone.addColorStop(1, rgba(B, 0));
      ctx.fillStyle = cone;
      ctx.beginPath();
      ctx.arc(cx, cy, R, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.strokeStyle = rgba(B, 0.55);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + Math.cos(sweep) * R, cy + Math.sin(sweep) * R);
    ctx.stroke();
    for (const p of pts) {
      const x = (p.gx + Math.cos(p.a + t * 0.05 * (p.s - 0.5)) * p.r) * w;
      const y = (p.gy + Math.sin(p.a + t * 0.05 * (p.s - 0.5)) * p.r * (w / h)) * h;
      let da = sweep - Math.atan2(y - cy, x - cx);
      da = ((da % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
      const lit = Math.max(0, 1 - da / 2.2);
      const c = lit > 0.6 ? D : lit > 0.2 ? B : A;
      ctx.fillStyle = rgba(c, 0.25 + lit * 0.7);
      ctx.beginPath();
      ctx.arc(x, y, 2 + lit * 2.5, 0, Math.PI * 2);
      ctx.fill();
      if (lit > 0.85) {
        ctx.strokeStyle = rgba(D, (lit - 0.85) * 3);
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(x, y, 9 + (1 - lit) * 40, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
  };
};

/** 4. Pulse waves: layers of heartbeat lines streaming across the screen at different speeds. */
const makeWaves = (): Draw => {
  const cols = [
    rgb("--c-accent-3", [14, 165, 233]),
    rgb("--c-accent", [79, 70, 229]),
    rgb("--c-accent-2", [124, 58, 237]),
    rgb("--c-accent-4", [192, 38, 211]),
  ];
  // one heartbeat shape, repeated: flat, P, QRS spike, T
  const beat = (u: number) => {
    const x = u - Math.floor(u);
    if (x < 0.42) return Math.sin(x * 40) * 0.02;
    if (x < 0.47) return -0.18 * Math.sin(((x - 0.42) / 0.05) * Math.PI);
    if (x < 0.5) return 0.5 * ((x - 0.47) / 0.03);
    if (x < 0.53) return 0.5 - 1.6 * ((x - 0.5) / 0.03);
    if (x < 0.56) return -1.1 + 1.1 * ((x - 0.53) / 0.03);
    if (x < 0.7) return 0.28 * Math.sin(((x - 0.6) / 0.1) * Math.PI) * (x > 0.6 ? 1 : 0);
    return 0;
  };
  const lines = Array.from({ length: 9 }, (_, i) => ({
    y: 0.08 + i * 0.11,
    amp: 26 + (i % 3) * 16,
    speed: 0.05 + (i % 4) * 0.025,
    period: 380 + (i % 3) * 160,
    c: cols[i % cols.length],
    a: 0.16 + (i % 3) * 0.1,
    off: i * 0.37,
  }));
  return (ctx, w, h, t, m) => {
    for (const L of lines) {
      const base = L.y * h;
      const near = m.y > -999 ? Math.max(0, 1 - Math.abs(m.y - base) / 160) : 0;
      ctx.strokeStyle = rgba(L.c, L.a + near * 0.35);
      ctx.lineWidth = 2 + near * 1.5;
      ctx.lineJoin = "round";
      ctx.beginPath();
      for (let x = 0; x <= w; x += 3) {
        const y = base - beat(x / L.period - t * L.speed * 4 + L.off) * L.amp * (1 + near * 0.6);
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      // a bright "pen" riding each line
      const px = ((t * 120 * (0.6 + L.speed * 4) + L.off * 700) % (w + 200)) - 100;
      const py = base - beat(px / L.period - t * L.speed * 4 + L.off) * L.amp * (1 + near * 0.6);
      const g = ctx.createRadialGradient(px, py, 0, px, py, 18);
      g.addColorStop(0, rgba(L.c, 0.8));
      g.addColorStop(1, rgba(L.c, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(px, py, 18, 0, Math.PI * 2);
      ctx.fill();
    }
  };
};

function CanvasBackdrop({ make, className }: { make: () => Draw; className?: string }) {
  const ref = useCanvas(make);
  return <canvas ref={ref} className={className} aria-hidden />;
}

export function LoginBackdrop({ kind, className }: { kind: BackdropKind; className?: string }) {
  if (kind === "aurora") return <CanvasBackdrop make={makeAurora} className={className} />;
  if (kind === "radar") return <CanvasBackdrop make={makeRadar} className={className} />;
  if (kind === "waves") return <CanvasBackdrop make={makeWaves} className={className} />;
  return <CrowdField className={className} />;
}
