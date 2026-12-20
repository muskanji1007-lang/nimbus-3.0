"use client";

import { useState } from "react";
import {
  SCHEDULE_DAYS,
  TECHNICAL_PROGRAM,
  type ScheduleSession,
} from "@/config/event";

type CategoryFilter = "ALL" | ScheduleSession["category"];

export function ScheduleSection() {
  const [activeDay, setActiveDay] = useState<"DAY 01" | "DAY 02">("DAY 01");
  const [filter, setFilter] = useState<CategoryFilter>("ALL");

  const visibleSessions = TECHNICAL_PROGRAM.filter(
    (item) =>
      item.day === activeDay && (filter === "ALL" || item.category === filter)
  );

  const activeDayMeta = SCHEDULE_DAYS.find((d) => d.key === activeDay);

  return (
    <section
      id="schedule"
      aria-labelledby="schedule-heading"
      className="border-t border-[#22282b] pt-14 pb-16"
    >
      <div className="flex flex-col justify-between gap-4 border-b border-[#2a3235] pb-5 md:flex-row md:items-end">
        <div>
          <p className="font-mono text-[10px] tracking-[0.2em] text-[#66726f]">
            02 {"//"} SCHEDULE
          </p>
          <h2
            id="schedule-heading"
            className="mt-1.5 text-2xl font-bold tracking-tight text-[#edf1ef] sm:text-3xl"
          >
            Technical Program
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Day Switcher */}
          <div className="flex border border-[#2a3235] bg-[#131719] font-mono text-[10px] tracking-[0.14em]">
            {SCHEDULE_DAYS.map((day) => (
              <button
                key={day.key}
                type="button"
                onClick={() => setActiveDay(day.key)}
                className={`px-3 py-1.5 transition ${
                  activeDay === day.key
                    ? "bg-[#8aa39b] font-bold text-[#0d1112]"
                    : "text-[#9aa5a2] hover:text-[#edf1ef]"
                }`}
              >
                {day.key}
              </button>
            ))}
          </div>

          {/* Track Filter */}
          <div className="flex border border-[#2a3235] bg-[#101416] font-mono text-[10px] tracking-[0.14em]">
            {(["ALL", "KEYNOTE", "LAB", "OPS"] as const).map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setFilter(cat)}
                className={`px-2.5 py-1.5 transition ${
                  filter === cat
                    ? "bg-[#1f2629] text-[#edf1ef]"
                    : "text-[#66726f] hover:text-[#9aa5a2]"
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Table Header */}
      <div className="flex items-center justify-between border-b border-[#1e2427] py-3 font-mono text-[10px] tracking-[0.18em] text-[#66726f]">
        <div className="grid w-full grid-cols-12 gap-4">
          <span className="col-span-3 sm:col-span-2">TIME</span>
          <span className="col-span-9 sm:col-span-7">SESSION</span>
          <span className="hidden text-right sm:col-span-3 sm:block">
            LOCATION
          </span>
        </div>
      </div>

      {/* Rows */}
      <div className="divide-y divide-[#1e2427] border-b border-[#2a3235]">
        {visibleSessions.map((session) => (
          <div
            key={session.id}
            className="grid grid-cols-12 items-start gap-4 py-5 transition hover:bg-[#131719]/70 sm:px-2"
          >
            <div className="col-span-3 font-mono text-xs text-[#9aa5a2] sm:col-span-2">
              <p>{session.time}</p>
              <span className="mt-1.5 inline-block border border-[#2a3235] bg-[#101416] px-1.5 py-0.5 text-[9px] tracking-wider text-[#8aa39b]">
                {session.category}
              </span>
            </div>

            <div className="col-span-9 sm:col-span-7">
              <h3 className="text-sm font-semibold text-[#edf1ef] sm:text-base">
                {session.title}
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#9aa5a2]">
                {session.description}
              </p>
              <p className="mt-2 font-mono text-[10px] tracking-[0.14em] text-[#66726f] sm:hidden">
                LOC: {session.location}
              </p>
            </div>

            <div className="hidden text-right font-mono text-[11px] tracking-[0.14em] text-[#9aa5a2] sm:col-span-3 sm:block">
              {session.location}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-3 flex items-center justify-between font-mono text-[10px] tracking-[0.16em] text-[#66726f]">
        <span>{activeDayMeta?.label}</span>
        <span>{visibleSessions.length} SESSIONS DISPLAYED</span>
      </div>
    </section>
  );
}
