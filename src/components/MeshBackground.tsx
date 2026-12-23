"use client";

import { useEffect, useRef } from "react";

interface SeedPoint {
  x: number;
  y: number;
  baseX: number;
  baseY: number;
  vx: number;
  vy: number;
  phase: number;
}

interface Triangle {
  a: number;
  b: number;
  c: number;
  cx: number;
  cy: number;
  r2: number;
}

function circumcircle(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  cx: number,
  cy: number
): { cx: number; cy: number; r2: number } | null {
  const d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
  if (Math.abs(d) < 1e-6) return null;

  const a2 = ax * ax + ay * ay;
  const b2 = bx * bx + by * by;
  const c2 = cx * cx + cy * cy;

  const ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d;
  const uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d;
  const r2 = (ax - ux) * (ax - ux) + (ay - uy) * (ay - uy);

  return { cx: ux, cy: uy, r2 };
}

/**
 * Computes Delaunay triangles via Bowyer-Watson so we can draw the dual
 * Voronoi cellular web (3-way polygonal junctions, zero vertex dots).
 */
function computeDelaunay(
  points: { x: number; y: number }[],
  width: number,
  height: number
): Triangle[] {
  const n = points.length;
  const margin = Math.max(width, height) * 2;
  const all = [
    ...points,
    { x: -margin, y: -margin },
    { x: width + margin * 2, y: -margin },
    { x: width * 0.5, y: height + margin * 2 },
  ];

  const st = circumcircle(
    all[n].x,
    all[n].y,
    all[n + 1].x,
    all[n + 1].y,
    all[n + 2].x,
    all[n + 2].y
  );
  if (!st) return [];

  let triangles: Triangle[] = [
    { a: n, b: n + 1, c: n + 2, cx: st.cx, cy: st.cy, r2: st.r2 },
  ];

  for (let i = 0; i < n; i++) {
    const px = all[i].x;
    const py = all[i].y;
    const bad: Triangle[] = [];

    for (const t of triangles) {
      const dx = px - t.cx;
      const dy = py - t.cy;
      if (dx * dx + dy * dy <= t.r2 + 1e-4) {
        bad.push(t);
      }
    }

    const edges: [number, number][] = [];
    for (const t of bad) {
      const triEdges: [number, number][] = [
        [t.a, t.b],
        [t.b, t.c],
        [t.c, t.a],
      ];
      for (const [u, v] of triEdges) {
        const shared = bad.some(
          (other) =>
            other !== t &&
            ((other.a === u && other.b === v) ||
              (other.b === u && other.a === v) ||
              (other.b === u && other.c === v) ||
              (other.c === u && other.b === v) ||
              (other.c === u && other.a === v) ||
              (other.a === u && other.c === v))
        );
        if (!shared) edges.push([u, v]);
      }
    }

    triangles = triangles.filter((t) => !bad.includes(t));

    for (const [u, v] of edges) {
      const cc = circumcircle(
        all[u].x,
        all[u].y,
        all[v].x,
        all[v].y,
        px,
        py
      );
      if (cc) {
        triangles.push({ a: u, b: v, c: i, cx: cc.cx, cy: cc.cy, r2: cc.r2 });
      }
    }
  }

  return triangles;
}

/**
 * Pure pitch-black (#000000) background with an animated Voronoi cellular mesh
 * matching the senior's Figma reference: deep cobalt edges in dark regions and
 * a crisp cyan focal glow behind the center hero/portal.
 */
export function MeshBackground() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let seeds: SeedPoint[] = [];
    let animationId = 0;
    const pointer = { x: -9999, y: -9999, active: false };

    const initSeeds = () => {
      const spacing = 115;
      const cols = Math.max(6, Math.ceil(width / spacing) + 2);
      const rows = Math.max(5, Math.ceil(height / spacing) + 2);
      const cellW = width / (cols - 2);
      const cellH = height / (rows - 2);

      seeds = [];
      for (let r = -1; r < rows - 1; r++) {
        for (let c = -1; c < cols - 1; c++) {
          const baseX = (c + 0.5 + (Math.random() - 0.5) * 0.68) * cellW;
          const baseY = (r + 0.5 + (Math.random() - 0.5) * 0.68) * cellH;
          seeds.push({
            x: baseX,
            y: baseY,
            baseX,
            baseY,
            vx: (Math.random() - 0.5) * 0.18,
            vy: (Math.random() - 0.5) * 0.18,
            phase: Math.random() * Math.PI * 2,
          });
        }
      }
    };

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      initSeeds();
    };

    const handlePointerMove = (e: MouseEvent) => {
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      pointer.active = true;
    };

    const handlePointerLeave = () => {
      pointer.active = false;
    };

    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", handlePointerMove);
    window.addEventListener("mouseleave", handlePointerLeave);

    const renderFrame = (time: number) => {
      ctx.fillStyle = "#000000";
      ctx.fillRect(0, 0, width, height);

      for (const s of seeds) {
        if (!prefersReducedMotion) {
          s.x += s.vx + Math.sin(time * 0.00045 + s.phase) * 0.1;
          s.y += s.vy + Math.cos(time * 0.0004 + s.phase) * 0.1;
          s.x += (s.baseX - s.x) * 0.006;
          s.y += (s.baseY - s.y) * 0.006;
        }
      }

      const triangles = computeDelaunay(seeds, width, height);

      // Map shared triangle edges so we connect adjacent circumcenters (Voronoi edges)
      const edgeMap = new Map<string, number>();
      const focalX = width * 0.46;
      const focalY = height * 0.36;
      const focalRadius = Math.min(width, height) * 0.52;
      const pulse = 0.9 + Math.sin(time * 0.0012) * 0.1;

      ctx.lineWidth = 1;

      for (let ti = 0; ti < triangles.length; ti++) {
        const t = triangles[ti];
        const triEdges: [number, number][] = [
          [t.a, t.b],
          [t.b, t.c],
          [t.c, t.a],
        ];

        for (const [u, v] of triEdges) {
          const key = u < v ? `${u}_${v}` : `${v}_${u}`;
          const otherIdx = edgeMap.get(key);
          if (otherIdx === undefined) {
            edgeMap.set(key, ti);
            continue;
          }

          const o = triangles[otherIdx];
          if (
            (t.cx < -150 && o.cx < -150) ||
            (t.cx > width + 150 && o.cx > width + 150) ||
            (t.cy < -150 && o.cy < -150) ||
            (t.cy > height + 150 && o.cy > height + 150)
          ) {
            continue;
          }

          const mx = (t.cx + o.cx) * 0.5;
          const my = (t.cy + o.cy) * 0.5;

          const distFocal = Math.hypot(mx - focalX, my - focalY);
          const focalGlow = Math.max(0, 1 - distFocal / focalRadius);

          let pointerGlow = 0;
          if (pointer.active) {
            const dp = Math.hypot(mx - pointer.x, my - pointer.y);
            if (dp < 190) {
              pointerGlow = (1 - dp / 190) * 0.55;
            }
          }

          // Edge fade towards outer corners so perimeter stays pure dark black
          const edgeDistX = Math.min(mx, width - mx) / (width * 0.22);
          const edgeDistY = Math.min(my, height - my) / (height * 0.22);
          const vignette = Math.max(
            0.08,
            Math.min(1, Math.min(edgeDistX, edgeDistY))
          );

          const intensity = Math.min(1, focalGlow * 0.92 * pulse + pointerGlow);
          const r = Math.round(22 + intensity * 68);
          const g = Math.round(52 + intensity * 168);
          const b = Math.round(108 + intensity * 147);
          const alpha = Math.min(
            0.78,
            (0.2 + intensity * 0.56) * vignette
          );

          ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(t.cx, t.cy);
          ctx.lineTo(o.cx, o.cy);
          ctx.stroke();
        }
      }

      if (!prefersReducedMotion) {
        animationId = window.requestAnimationFrame(renderFrame);
      }
    };

    animationId = window.requestAnimationFrame(renderFrame);

    return () => {
      window.cancelAnimationFrame(animationId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("mousemove", handlePointerMove);
      window.removeEventListener("mouseleave", handlePointerLeave);
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-black"
    >
      <canvas ref={canvasRef} className="h-full w-full" />
    </div>
  );
}
