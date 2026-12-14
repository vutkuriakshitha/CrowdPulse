"use client";

import { useEffect, useRef } from "react";

/**
 * Decorative, animated "crowd" for the sign-in page: hundreds of dots drift along a
 * flowing field like people moving through a venue. Dots glow from indigo to magenta
 * where they bunch up, close neighbours are linked, the pointer pushes people aside,
 * and a heartbeat ring pulses out from the densest spot every few seconds.
 * Purely visual: it shows no measured data. Light theme only.
 */
type P = { x: number; y: number; vx: number; vy: number; r: number; age: number; life: number };

const CELL = 36;

function mix(a: number[], b: number[], t: number) {
  return a.map((v, i) => Math.round(v + (b[i] - v) * t));
}
/** Reads a brand colour ("R G B" triplet) from the CSS variables in globals.css. */
function cssRgb(name: string, fallback: number[]) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim().split(/\s+/).map(Number);
  return v.length === 3 && v.every(Number.isFinite) ? v : fallback;
}

export function CrowdField({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const LOW = cssRgb("--c-accent", [79, 70, 229]);
    const MID = cssRgb("--c-accent-2", [124, 58, 237]);
    const HIGH = cssRgb("--c-accent-4", [192, 38, 211]);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let w = 0;
    let h = 0;
    let dpr = 1;
    let ps: P[] = [];
    let raf = 0;
    const mouse = { x: -9999, y: -9999 };
    let rings: { x: number; y: number; t0: number }[] = [];
    let lastRing = 0;

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.min(800, Math.round((w * h) / 2000));
      ps = Array.from({ length: n }, () => ({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: 0,
        vy: 0,
        r: 1.8 + Math.random() * 2,
        age: Math.random() * 600,
        life: 500 + Math.random() * 700,
      }));
    };

    const step = (now: number) => {
      const t = now / 1000;
      ctx.clearRect(0, 0, w, h);

      // Flow field: two slow "streams" of people that swirl and merge.
      for (const p of ps) {
        const a =
          Math.sin(p.x * 0.0032 + t * 0.25) * 1.6 +
          Math.cos(p.y * 0.0041 - t * 0.18) * 1.4 +
          Math.sin((p.x + p.y) * 0.0012 + t * 0.1);
        p.vx += Math.cos(a) * 0.06;
        p.vy += Math.sin(a) * 0.06;
        const dx = p.x - mouse.x;
        const dy = p.y - mouse.y;
        const d2 = dx * dx + dy * dy;
        if (d2 < 120 * 120) {
          const f = (1 - Math.sqrt(d2) / 120) * 0.9;
          const d = Math.sqrt(d2) || 1;
          p.vx += (dx / d) * f;
          p.vy += (dy / d) * f;
        }
        // People drift in and out, so streams form but the field never empties.
        p.vx += (Math.random() - 0.5) * 0.12;
        p.vy += (Math.random() - 0.5) * 0.12;
        if (++p.age > p.life) {
          p.x = Math.random() * w;
          p.y = Math.random() * h;
          p.vx = p.vy = 0;
          p.age = 0;
        }
        p.vx *= 0.94;
        p.vy *= 0.94;
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < -10) p.x = w + 10;
        if (p.x > w + 10) p.x = -10;
        if (p.y < -10) p.y = h + 10;
        if (p.y > h + 10) p.y = -10;
      }

      // Grid buckets for neighbour search and local density.
      const cols = Math.ceil(w / CELL) + 1;
      const grid = new Map<number, number[]>();
      ps.forEach((p, i) => {
        const k = Math.floor(p.y / CELL) * cols + Math.floor(p.x / CELL);
        const arr = grid.get(k);
        if (arr) arr.push(i);
        else grid.set(k, [i]);
      });
      let densest = { k: -1, n: 0 };
      grid.forEach((v, k) => {
        if (v.length > densest.n) densest = { k, n: v.length };
      });

      // Heartbeat ring from the densest spot.
      if (!reduce && now - lastRing > 2600 && densest.k >= 0) {
        lastRing = now;
        rings.push({ x: (densest.k % cols) * CELL + CELL / 2, y: Math.floor(densest.k / cols) * CELL + CELL / 2, t0: now });
      }
      rings = rings.filter((r) => now - r.t0 < 2200);
      for (const r of rings) {
        const k = (now - r.t0) / 2200;
        ctx.beginPath();
        ctx.arc(r.x, r.y, 20 + k * 260, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(${MID[0]}, ${MID[1]}, ${MID[2]}, ${0.35 * (1 - k)})`;
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // Links between close neighbours.
      ctx.lineWidth = 1;
      ps.forEach((p, i) => {
        const cx = Math.floor(p.x / CELL);
        const cy = Math.floor(p.y / CELL);
        for (let oy = 0; oy <= 1; oy++)
          for (let ox = -1; ox <= 1; ox++) {
            if (oy === 0 && ox < 0) continue;
            const arr = grid.get((cy + oy) * cols + cx + ox);
            if (!arr) continue;
            for (const j of arr) {
              if (j <= i) continue;
              const q = ps[j];
              const dx = p.x - q.x;
              const dy = p.y - q.y;
              const d2 = dx * dx + dy * dy;
              if (d2 < 30 * 30) {
                ctx.strokeStyle = `rgba(${LOW[0]}, ${LOW[1]}, ${LOW[2]}, ${0.3 * (1 - Math.sqrt(d2) / 30)})`;
                ctx.beginPath();
                ctx.moveTo(p.x, p.y);
                ctx.lineTo(q.x, q.y);
                ctx.stroke();
              }
            }
          }
      });

      // Dots, coloured by how bunched up they are; dots hit by a ring light up.
      for (const p of ps) {
        const n = grid.get(Math.floor(p.y / CELL) * cols + Math.floor(p.x / CELL))?.length ?? 1;
        const d = Math.min(1, (n - 1) / 6);
        let glow = 0;
        for (const r of rings) {
          const rad = 20 + ((now - r.t0) / 2200) * 260;
          const dist = Math.hypot(p.x - r.x, p.y - r.y);
          if (Math.abs(dist - rad) < 14) glow = Math.max(glow, 1 - Math.abs(dist - rad) / 14);
        }
        const c = d < 0.5 ? mix(LOW, MID, d * 2) : mix(MID, HIGH, (d - 0.5) * 2);
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r + glow * 1.6 + d * 0.8, 0, Math.PI * 2);
        const fade = Math.min(1, p.age / 60, (p.life - p.age) / 60);
        ctx.fillStyle = `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${(0.5 + d * 0.4 + glow * 0.3) * fade})`;
        ctx.fill();
      }

      if (!reduce) raf = requestAnimationFrame(step);
    };

    const onMove = (e: PointerEvent) => {
      const b = canvas.getBoundingClientRect();
      mouse.x = e.clientX - b.left;
      mouse.y = e.clientY - b.top;
    };
    const onLeave = () => {
      mouse.x = mouse.y = -9999;
    };

    resize();
    raf = requestAnimationFrame(step);
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerleave", onLeave);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  return <canvas ref={ref} className={className} aria-hidden />;
}
