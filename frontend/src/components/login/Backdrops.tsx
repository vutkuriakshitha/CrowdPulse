"use client";

import { useEffect, useRef } from "react";

/**
 * Animated background for the sign-in page (the "Ocean mesh" the user chose): a slow, silky
 * gradient rendered on the GPU. Decorative only (no data), light theme, brand colours from
 * the CSS variables, and still when the OS asks for reduced motion.
 */

function rgb(el: Element, name: string, fb: number[]) {
  const v = getComputedStyle(el).getPropertyValue(name).trim().split(/\s+/).map(Number);
  return v.length === 3 && v.every(Number.isFinite) ? v : fb;
}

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
    set("c1", rgb(canvas, "--c-accent", [29, 78, 216]));
    set("c2", rgb(canvas, "--c-accent-4", [6, 182, 212]));
    set("c3", rgb(canvas, "--c-accent-3", [30, 58, 138]));
    set("bg", rgb(canvas, "--c-canvas", [245, 248, 252]));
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

export function LoginBackdrop({ className }: { className?: string }) {
  return <MeshGradient className={className} />;
}
