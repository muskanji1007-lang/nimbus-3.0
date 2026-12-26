"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

interface HoverLettersProps {
  text: string;
  className?: string;
  variant?: "hero" | "heading";
}

interface LetterOffset {
  lift: number;
  tilt: number;
  scale: number;
  intensity: number;
}

const ZERO_OFFSET: LetterOffset = { lift: 0, tilt: 0, scale: 1, intensity: 0 };

/**
 * Per-letter interactive hover effect modeled after CCC's new website:
 * combines crisp cyan stroke/glow illumination with springy proximity
 * lift, tilt, and scale that tapers across neighboring letters.
 */
export function HoverLetters({
  text,
  className = "",
  variant = "heading",
}: HoverLettersProps) {
  const containerRef = useRef<HTMLSpanElement | null>(null);
  const letterRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const reducedMotionRef = useRef(false);
  const [offsets, setOffsets] = useState<LetterOffset[]>(() =>
    Array.from({ length: text.length }, () => ZERO_OFFSET)
  );

  useEffect(() => {
    reducedMotionRef.current = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
  }, []);

  const handleMouseMove = useCallback(
    (e: React.MouseEvent<HTMLSpanElement>) => {
      if (reducedMotionRef.current) return;
      const pointerX = e.clientX;
      const pointerY = e.clientY;
      const radius = variant === "hero" ? 135 : 95;

      const next: LetterOffset[] = Array.from(
        { length: text.length },
        (_, idx) => {
          const char = text[idx];
          if (char === " ") return ZERO_OFFSET;
          const el = letterRefs.current[idx];
          if (!el) return ZERO_OFFSET;

          const rect = el.getBoundingClientRect();
          const cx = rect.left + rect.width * 0.5;
          const cy = rect.top + rect.height * 0.5;
          const dist = Math.hypot(pointerX - cx, pointerY - cy);

          if (dist >= radius) return ZERO_OFFSET;

          const proximity = 1 - dist / radius;
          const eased = proximity * proximity;
          const dxNorm = Math.max(-1, Math.min(1, (cx - pointerX) / 48));

          return {
            lift: -(variant === "hero" ? 9 : 5.5) * eased,
            tilt: dxNorm * (variant === "hero" ? 9 : 6) * eased,
            scale: 1 + (variant === "hero" ? 0.14 : 0.09) * eased,
            intensity: eased,
          };
        }
      );

      setOffsets(next);
    },
    [text, variant]
  );

  const handleMouseLeave = useCallback(() => {
    setOffsets(Array.from({ length: text.length }, () => ZERO_OFFSET));
  }, [text.length]);

  const wordEntries = useMemo(() => {
    const entries: { word: string; start: number }[] = [];
    let offset = 0;
    for (const word of text.split(" ")) {
      entries.push({ word, start: offset });
      offset += word.length + 1;
    }
    return entries;
  }, [text]);

  return (
    <span
      ref={containerRef}
      aria-label={text}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className={`inline-flex flex-wrap items-baseline ${className}`}
    >
      {wordEntries.map(({ word, start: wordStart }, wordIdx) => {
        return (
          <span
            key={`${word}-${wordStart}`}
            aria-hidden="true"
            className="inline-flex whitespace-nowrap"
          >
            {Array.from(word).map((char, charIdx) => {
              const idx = wordStart + charIdx;
              const off = offsets[idx] ?? ZERO_OFFSET;
              const active = off.intensity > 0.05;

              const style: React.CSSProperties = {
                transform: `translate3d(0, ${off.lift.toFixed(2)}px, 0) rotate(${off.tilt.toFixed(2)}deg) scale(${off.scale.toFixed(3)})`,
                transformOrigin: "50% 80%",
                transition:
                  "transform 0.39s cubic-bezier(0.2, 0.82, 0.2, 1.15), color 0.25s ease, filter 0.25s ease, -webkit-text-stroke-color 0.25s ease",
              };

              if (variant === "hero") {
                style.paintOrder = "stroke fill";
                style.WebkitTextStroke = active
                  ? `${(1.2 + off.intensity * 1.1).toFixed(2)}px rgba(92, 208, 255, ${(0.55 + off.intensity * 0.45).toFixed(2)})`
                  : "1px rgba(56, 189, 248, 0.28)";
                style.filter = active
                  ? `drop-shadow(0 0 ${(6 + off.intensity * 12).toFixed(1)}px rgba(46, 184, 255, ${(0.35 + off.intensity * 0.45).toFixed(2)}))`
                  : "none";
              } else if (active) {
                style.color = "#7dd3fc";
                style.filter = `drop-shadow(0 0 ${(4 + off.intensity * 6).toFixed(1)}px rgba(46, 184, 255, ${(0.25 + off.intensity * 0.35).toFixed(2)}))`;
              }

              return (
                <span
                  key={idx}
                  ref={(el) => {
                    letterRefs.current[idx] = el;
                  }}
                  style={style}
                  className={`inline-block cursor-default select-none ${
                    variant === "hero"
                      ? "bg-gradient-to-b from-white via-[#d4eeff] to-[#38bdf8] bg-clip-text text-transparent"
                      : ""
                  }`}
                >
                  {char}
                </span>
              );
            })}
            {wordIdx < wordEntries.length - 1 && (
              <span className="inline-block w-[0.32em]">&nbsp;</span>
            )}
          </span>
        );
      })}
    </span>
  );
}
