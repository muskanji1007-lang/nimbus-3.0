import type { YearOfStudy } from "@/types/registration";

export const EVENT_CONFIG = {
  organization: "CLOUD COMPUTING CELL, AKGEC",
  shortOrg: "CCC, AKGEC",
  establishedLine: "GHAZIABAD • ESTD DEC 2015",
  nodeMeta: "NODE 01 // UNIT 45",
  figureMeta: "FIG 01.0  REV 3.0",
  eventName: "NIMBUS 3.0",
  eventCode: "CCC-NMB-3.0",
  heroSubtitle: "A technical event on cloud, DevOps and infrastructure.",
  specs: [
    {
      index: "01 / DATE",
      value: "18–19 APRIL 2026",
      sub: "09:30 – 17:30 IST",
    },
    {
      index: "02 / VENUE",
      value: "CS / IT BLOCK",
      sub: "AKGEC, Ghaziabad",
    },
    {
      index: "03 / MODE",
      value: "IN-PERSON",
      sub: "On-Campus Lab & Hall",
    },
  ],
  about: {
    sectionNumber: "01",
    sectionLabel: "ABOUT THE CELL",
    heading: "Engineering systems from first principles at AKGEC.",
    paragraphs: [
      "The Cloud Computing Cell (CCC) is a student-run technical society at Ajay Kumar Garg Engineering College, Ghaziabad, dedicated to distributed systems, cloud infrastructure, container orchestration, and practical DevOps engineering.",
      "NIMBUS 3.0 brings together student builders, alumni infrastructure engineers, and systems practitioners for two days of architecture breakdowns, live deployment labs, and production post-mortems—without marketing fluff.",
    ],
    stats: [
      { value: "140+", label: "ACTIVE MEMBERS" },
      { value: "28", label: "EVENTS HELD" },
      { value: "2015", label: "ESTABLISHED" },
    ],
  },
  contactEmail: "ccc@akgec.ac.in",
  copyright: "© 2026 CCC AKGEC GHAZIABAD",
  socials: [
    { label: "GITHUB", href: "https://github.com" },
    { label: "LINKEDIN", href: "https://linkedin.com" },
    { label: "X / TWITTER", href: "https://x.com" },
    { label: "INSTAGRAM", href: "https://instagram.com" },
  ],
} as const;

export const BRANCH_OPTIONS = [
  "CSE",
  "CS",
  "IT",
  "CSE (AI & ML)",
  "CSE (DS)",
  "CS & IT",
  "ECE",
  "EN",
  "ME",
  "CE",
  "MCA",
  "Other",
] as const;

export const YEAR_OPTIONS: readonly YearOfStudy[] = [
  "1st Year",
  "2nd Year",
  "3rd Year",
  "4th Year",
] as const;

export interface ScheduleSession {
  id: string;
  day: "DAY 01" | "DAY 02";
  time: string;
  title: string;
  description: string;
  location: string;
  category: "KEYNOTE" | "LAB" | "OPS";
}

export const SCHEDULE_DAYS = [
  { key: "DAY 01" as const, label: "DAY 01 — 18 APR 2026" },
  { key: "DAY 02" as const, label: "DAY 02 — 19 APR 2026" },
] as const;

export const TECHNICAL_PROGRAM: readonly ScheduleSession[] = [
  {
    id: "d1-checkin",
    day: "DAY 01",
    time: "09:30 IST",
    title: "Check-in & Hardware Credentialing",
    description:
      "Delegate verification, lab network provisioning, and printed datasheet pickup.",
    location: "ATRIUM DESK",
    category: "OPS",
  },
  {
    id: "d1-keynote",
    day: "DAY 01",
    time: "10:30 IST",
    title: "Keynote: Bare-Metal Kubernetes & Edge Clusters",
    description:
      "Raghavendra Nair — Senior Infrastructure Engineer, Alumni Track.",
    location: "SEMINAR HALL 1",
    category: "KEYNOTE",
  },
  {
    id: "d1-cicd",
    day: "DAY 01",
    time: "12:15 IST",
    title: "Hands-on Lab: Zero-Downtime CI/CD Pipelines",
    description:
      "Terraform, immutable AMIs, and automated rollback drills on live nodes.",
    location: "CCC LAB 02",
    category: "LAB",
  },
  {
    id: "d1-ebpf",
    day: "DAY 01",
    time: "14:30 IST",
    title: "Observability Under Load: eBPF & Prometheus",
    description:
      "Kernel-level telemetry and low-overhead tracing for distributed workloads.",
    location: "SEMINAR HALL 1",
    category: "KEYNOTE",
  },
  {
    id: "d1-sprint",
    day: "DAY 01",
    time: "16:15 IST",
    title: "Infrastructure Architecture Sprint Briefing",
    description:
      "Problem statements, fault-injection rules, and Day 02 evaluation criteria.",
    location: "MAIN AUDITORIUM",
    category: "OPS",
  },
  {
    id: "d2-chaos",
    day: "DAY 02",
    time: "09:45 IST",
    title: "Lab: Fault Injection & Chaos Engineering",
    description:
      "Simulating network partitions, pod evictions, and automated circuit breakers.",
    location: "CCC LAB 02",
    category: "LAB",
  },
  {
    id: "d2-build",
    day: "DAY 02",
    time: "11:30 IST",
    title: "Architecture Sprint Execution Window",
    description:
      "Live infrastructure provisioning, Helm deployments, and mentor architecture reviews.",
    location: "CS / IT BLOCK LABS",
    category: "LAB",
  },
  {
    id: "d2-postmortem",
    day: "DAY 02",
    time: "15:00 IST",
    title: "Production Post-Mortems & Cluster Demos",
    description:
      "Live latency/throughput audits, root-cause walkthroughs, and closing awards.",
    location: "SEMINAR HALL 1",
    category: "KEYNOTE",
  },
] as const;
