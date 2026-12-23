"use client";

import { useEffect, useRef } from "react";

interface MeshNode {
  x: number;
  y: number;
  baseX: number;
  baseY: number;
  vx: number;
  vy: number;
  phase: number;
  radius: number;
}

/**
 * Renders a deep-black (#03060c) animated glowing cyan polygonal mesh
 * inspired by the Nimbus Figma backdrop, with gentle node drift,
 * ambient core pulse, and subtle pointer illumination.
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
    let nodes: MeshNode[] = [];
    let animationId = 0;
    const pointer = { x: -9999, y: -9999, active: false };

    const initNodes = () => {
      const cols = Math.max(7, Math.floor(width / 150));
      const rows = Math.max(5, Math.floor(height / 145));
      const cellW = width / cols;
      const cellH = height / rows;

      nodes = [];
      for (let r = 0; r <= rows; r++) {
        for (let c = 0; c <= cols; c++) {
          const jitterX = (Math.random() - 0.5) * cellW * 0.72;
          const jitterY = (Math.random() - 0.5) * cellH * 0.72;
          const baseX = c * cellW + jitterX;
          const baseY = r * cellH + jitterY;
          nodes.push({
            x: baseX,
            y: baseY,
            baseX,
            baseY,
            vx: (Math.random() - 0.5) * 0.35,
            vy: (Math.random() - 0.5) * 0.35,
            phase: Math.random() * Math.PI * 2,
            radius: 1.2 + Math.random() * 1.1,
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
      initNodes();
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

    const maxDist = 210;

    const renderFrame = (time: number) => {
      ctx.clearRect(0, 0, width, height);

      // Ambient central mesh glow matching the Figma focal halo
      const focalX = width * 0.48;
      const focalY = height * 0.4;
      const pulse = 0.88 + Math.sin(time * 0.0011) * 0.12;
      const haloRadius = Math.max(width, height) * 0.48;

      const halo = ctx.createRadialGradient(
        focalX,
        focalY,
        10,
        focalX,
        focalY,
        haloRadius
      );
      halo.addColorStop(0, `rgba(46, 184, 255, ${0.14 * pulse})`);
      halo.addColorStop(0.45, `rgba(14, 165, 233, ${0.055 * pulse})`);
      halo.addColorStop(1, "rgba(3, 6, 12, 0)");
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, width, height);

      // Update node positions with gentle bounded drift
      for (const node of nodes) {
        if (!prefersReducedMotion) {
          node.x += node.vx + Math.sin(time * 0.0008 + node.phase) * 0.16;
          node.y += node.vy + Math.cos(time * 0.0007 + node.phase) * 0.16;

          const dxBase = node.baseX - node.x;
          const dyBase = node.baseY - node.y;
          node.x += dxBase * 0.008;
          node.y += dyBase * 0.008;
        }
      }

      // Draw polygonal edges with focal + pointer luminance
      ctx.lineWidth = 1;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const distSq = dx * dx + dy * dy;
          if (distSq > maxDist * maxDist) continue;

          const dist = Math.sqrt(distSq);
          const distAlpha = 1 - dist / maxDist;

          const midX = (a.x + b.x) * 0.5;
          const midY = (a.y + b.y) * 0.5;
          const focalDist = Math.hypot(midX - focalX, midY - focalY);
          const focalWeight = Math.max(
            0.14,
            1 - focalDist / (Math.max(width, height) * 0.62)
          );

          let pointerBoost = 0;
          if (pointer.active) {
            const pDist = Math.hypot(midX - pointer.x, midY - pointer.y);
            if (pDist < 220) {
              pointerBoost = (1 - pDist / 220) * 0.35;
            }
          }

          const alpha = Math.min(
            0.62,
            distAlpha * focalWeight * 0.48 * pulse + pointerBoost * distAlpha
          );
          if (alpha < 0.025) continue;

          ctx.strokeStyle = `rgba(56, 189, 248, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        }
      }

      // Draw subtle glowing vertices
      for (const node of nodes) {
        const focalDist = Math.hypot(node.x - focalX, node.y - focalY);
        const focalWeight = Math.max(
          0.12,
          1 - focalDist / (Math.max(width, height) * 0.6)
        );
        const shimmer = 0.65 + 0.35 * Math.sin(time * 0.002 + node.phase);
        const alpha = Math.min(0.8, focalWeight * 0.55 * shimmer);

        ctx.fillStyle = `rgba(125, 211, 252, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(node.x, node.y, node.radius, 0, Math.PI * 2);
        ctx.fill();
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
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-[#03060c]"
    >
      <canvas ref={canvasRef} className="h-full w-full" />
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,transparent_30%,rgba(3,6,12,0.85)_100%)]" />
    </div>
  );
}
