"use client";

import { useEffect, useRef } from "react";

/**
 * Animated backgrounds for the sign-in page. Decorative only (no data), light theme,
 * brand colours from globals.css, and still when the OS asks for reduced motion.
 */
export type BackdropKind = "mesh" | "contours" | "horizon";
export const BACKDROPS: BackdropKind[] = ["mesh", "contours", "horizon"];

function rgb(name: string, fb: number[]) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim().split(/\s+/).map(Number);
  return v.length === 3 && v.every(Number.isFinite) ? v : fb;
}
const rgba = (c: number[], a: number) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;

/* ───────────── 1. Mesh: a slow, silky gradient field rendered on the GPU ───────────── */

const VERT = `attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }`;
const FRAG = `
precision highp float;
uniform vec2 res; uniform float t;
uniform vec3 c1; uniform vec3 c2; uniform vec3 c3; uniform vec3 bg;
float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float n(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
  return mix(mix(h(i), h(i+vec2(1,0)), f.x), mix(h(i+vec2(0,1)), h(i+vec2(1,1)), f.x), f.y); }
float fbm(vec2 p){ float v = 0.0, a = 0.5; for (int k = 0; k < 5; k++){ v += a*n(p); p *= 2.02; a *= 0.5; } return v; }
void main(){
  vec2 uv = gl_FragCoord.xy / res; vec2 q = uv * vec2(res.x/res.y, 1.0) * 1.6;
  float s = t * 0.035;
  vec2 w = vec2(fbm(q + vec2(s, -s)), fbm(q + vec2(5.2 - s, 1.3 + s)));
  float f = fbm(q + 2.2*w + vec2(s*2.0, 0.0));
  vec3 col = mix(c1, c2, smoothstep(0.25, 0.75, f));
  col = mix(col, c3, smoothstep(0.45, 0.9, w.x));
  // colour lives in a sweeping diagonal band to the right; the rest stays airy white
  float band = smoothstep(0.6, 1.2, uv.x*0.95 + uv.y*0.4 + (f-0.5)*0.5);
  col = mix(bg, col, band * 0.78);
  // soft grain so the gradient never bands
  col += (h(gl_FragCoord.xy + t) - 0.5) * 0.012;
  gl_FragColor = vec4(col, 1.0);
}`;

function MeshGradient({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const gl = canvas?.getContext("webgl", { antialias: false, premultipliedAlpha: false });
    if (!canvas || !gl) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const sh = (type: number, src: string) => {
      const s = gl.createShader(type)!;
      gl.shaderSource(s, src);
      gl.compileShader(s);
      return s;
    };
    const prog = gl.createProgram()!;
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const u = (k: string) => gl.getUniformLocation(prog, k);
    const set = (k: string, c: number[]) => gl.uniform3f(u(k), c[0] / 255, c[1] / 255, c[2] / 255);
    set("c1", rgb("--c-accent", [29, 78, 216]));
    set("c2", rgb("--c-accent-4", [6, 182, 212]));
    set("c3", rgb("--c-accent-3", [30, 58, 138]));
    set("bg", rgb("--c-canvas", [245, 248, 252]));
    let raf = 0;
    const resize = () => {
      // half resolution: the field is soft, and this keeps laptops cool
      const s = 0.5;
      canvas.width = Math.max(1, Math.round(canvas.clientWidth * s));
      canvas.height = Math.max(1, Math.round(canvas.clientHeight * s));
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.uniform2f(u("res"), canvas.width, canvas.height);
    };
    const start = performance.now() - 40000;
    const loop = (now: number) => {
      gl.uniform1f(u("t"), (now - start) / 1000);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      if (!reduce) raf = requestAnimationFrame(loop);
    };
    resize();
    raf = requestAnimationFrame(loop);
    window.addEventListener("resize", resize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
    };
  }, []);
  return <canvas ref={ref} className={className} aria-hidden />;
}

/* ───────────── shared 2D canvas loop ───────────── */

type Draw = (ctx: CanvasRenderingContext2D, w: number, h: number, t: number) => void;

function Canvas2D({ make, className }: { make: () => Draw; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const draw = make();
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
      draw(ctx, w, h, now / 1000);
      if (!reduce) raf = requestAnimationFrame(loop);
    };
    resize();
    raf = requestAnimationFrame(loop);
    window.addEventListener("resize", resize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
    };
  }, [make]);
  return <canvas ref={ref} className={className} aria-hidden />;
}

/* smooth 2D value noise */
const perm = Array.from({ length: 512 }, (_, i) => ((i * 2654435761) >>> 0) % 997 / 997);
function vnoise(x: number, y: number) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const fx = x - xi;
  const fy = y - yi;
  const r = (a: number, b: number) => perm[(((a * 73856093) ^ (b * 19349663)) >>> 0) % 512];
  const u = fx * fx * (3 - 2 * fx);
  const v = fy * fy * (3 - 2 * fy);
  const a = r(xi, yi) + (r(xi + 1, yi) - r(xi, yi)) * u;
  const b = r(xi, yi + 1) + (r(xi + 1, yi + 1) - r(xi, yi + 1)) * u;
  return a + (b - a) * v;
}

/* ───────────── 2. Contours: a living topographic / density map ───────────── */

const makeContours = (): Draw => {
  const A = rgb("--c-accent", [29, 78, 216]);
  const N = rgb("--c-accent-3", [30, 58, 138]);
  const C = rgb("--c-accent-4", [6, 182, 212]);
  const STEP = 9;
  const LEVELS = 14;
  return (ctx, w, h, t) => {
    const cols = Math.ceil(w / STEP) + 1;
    const rows = Math.ceil(h / STEP) + 1;
    const f = new Float32Array(cols * rows);
    const s = t * 0.04;
    for (let j = 0; j < rows; j++)
      for (let i = 0; i < cols; i++) {
        const x = (i * STEP) / 260;
        const y = (j * STEP) / 260;
        f[j * cols + i] = vnoise(x + s, y - s * 0.6) * 0.65 + vnoise(x * 2.1 - s, y * 2.1 + s) * 0.35;
      }
    for (let l = 1; l < LEVELS; l++) {
      const iso = 0.12 + (l / LEVELS) * 0.76;
      const major = l % 4 === 0;
      const c = l > LEVELS * 0.66 ? C : l > LEVELS * 0.33 ? A : N;
      ctx.strokeStyle = rgba(c, major ? 0.38 : 0.16);
      ctx.lineWidth = major ? 1.4 : 1;
      ctx.beginPath();
      for (let j = 0; j < rows - 1; j++)
        for (let i = 0; i < cols - 1; i++) {
          const a = f[j * cols + i];
          const b = f[j * cols + i + 1];
          const cc = f[(j + 1) * cols + i + 1];
          const d = f[(j + 1) * cols + i];
          const k = (a > iso ? 8 : 0) | (b > iso ? 4 : 0) | (cc > iso ? 2 : 0) | (d > iso ? 1 : 0);
          if (k === 0 || k === 15) continue;
          const x = i * STEP;
          const y = j * STEP;
          const lerp = (p: number, q: number) => (iso - p) / (q - p || 1e-6);
          const top: [number, number] = [x + lerp(a, b) * STEP, y];
          const right: [number, number] = [x + STEP, y + lerp(b, cc) * STEP];
          const bottom: [number, number] = [x + lerp(d, cc) * STEP, y + STEP];
          const left: [number, number] = [x, y + lerp(a, d) * STEP];
          const seg = (p: [number, number], q: [number, number]) => {
            ctx.moveTo(p[0], p[1]);
            ctx.lineTo(q[0], q[1]);
          };
          switch (k) {
            case 1: case 14: seg(left, bottom); break;
            case 2: case 13: seg(bottom, right); break;
            case 3: case 12: seg(left, right); break;
            case 4: case 11: seg(top, right); break;
            case 5: seg(left, top); seg(bottom, right); break;
            case 6: case 9: seg(top, bottom); break;
            case 7: case 8: seg(left, top); break;
            case 10: seg(left, bottom); seg(top, right); break;
          }
        }
      ctx.stroke();
    }
  };
};

/* ───────────── 3. Horizon: a venue floor in perspective with flows of people ───────────── */

const makeHorizon = (): Draw => {
  const A = rgb("--c-accent", [29, 78, 216]);
  const N = rgb("--c-accent-3", [30, 58, 138]);
  const C = rgb("--c-accent-4", [6, 182, 212]);
  const LANES = 36;
  const runners = Array.from({ length: 70 }, () => ({ lane: Math.floor(Math.random() * LANES), z: Math.random(), v: 0.04 + Math.random() * 0.08 }));
  let last = 0;
  return (ctx, w, h, t) => {
    const dt = last ? Math.min(0.05, t - last) : 0;
    last = t;
    const hy = h * 0.56; // horizon
    const vx = w * 0.4; // vanishing point x
    const floor = h - hy;
    const proj = (lx: number, z: number) => {
      // lx in [-1, 1] across the floor, z in [0 (far), 1 (near)]
      const d = 0.04 + z * z * 0.96;
      return [vx + lx * w * 1.6 * d, hy + floor * d] as const;
    };
    // glow on the horizon
    const g = ctx.createRadialGradient(vx, hy, 0, vx, hy, w * 0.55);
    g.addColorStop(0, rgba(C, 0.22));
    g.addColorStop(0.4, rgba(A, 0.08));
    g.addColorStop(1, rgba(A, 0));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    // radial lanes
    for (let i = 0; i <= LANES; i++) {
      const lx = -1 + (2 * i) / LANES;
      const [x0, y0] = proj(lx, 0);
      const [x1, y1] = proj(lx, 1.15);
      const lg = ctx.createLinearGradient(x0, y0, x1, y1);
      lg.addColorStop(0, rgba(N, 0));
      lg.addColorStop(1, rgba(N, 0.22));
      ctx.strokeStyle = lg;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }
    // cross lines gliding toward the viewer
    const off = (t * 0.06) % (1 / 14);
    for (let k = 0; k < 16; k++) {
      const z = k / 14 + off;
      if (z > 1.1) continue;
      const [xa, ya] = proj(-1, z);
      const [xb] = proj(1, z);
      ctx.strokeStyle = rgba(N, 0.04 + z * 0.2);
      ctx.beginPath();
      ctx.moveTo(xa, ya);
      ctx.lineTo(xb, ya);
      ctx.stroke();
    }
    // people flowing along lanes, with light trails
    for (const r of runners) {
      r.z += r.v * dt * (0.4 + r.z);
      if (r.z > 1.1) {
        r.z = 0;
        r.lane = Math.floor(Math.random() * LANES);
      }
      const lx = -1 + (2 * (r.lane + 0.5)) / LANES;
      const [x, y] = proj(lx, r.z);
      const [tx, ty] = proj(lx, Math.max(0, r.z - 0.12));
      const tg = ctx.createLinearGradient(tx, ty, x, y);
      tg.addColorStop(0, rgba(C, 0));
      tg.addColorStop(1, rgba(A, 0.6 * Math.min(1, r.z * 2)));
      ctx.strokeStyle = tg;
      ctx.lineWidth = 0.6 + r.z * 2.4;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(x, y);
      ctx.stroke();
    }
  };
};

export function LoginBackdrop({ kind, className }: { kind: BackdropKind; className?: string }) {
  if (kind === "contours") return <Canvas2D make={makeContours} className={className} />;
  if (kind === "horizon") return <Canvas2D make={makeHorizon} className={className} />;
  return <MeshGradient className={className} />;
}
