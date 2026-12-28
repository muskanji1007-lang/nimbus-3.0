import type { ResidenceType, YearOfStudy } from "@/types/registration";

export const EVENT_CONFIG = {
  organization: "CLOUD COMPUTING CELL, AKGEC",
  shortOrg: "CCC, AKGEC",
  tagline: "THINK · DEVELOP · DEPLOY",
  websiteUrl: "https://www.cccakgec.com/",
  eventName: "NIMBUS 3.0",
  eventCode: "CCC-NMB-3.0",
  heroSubtitle:
    "Annual flagship technical workshop & hands-on engineering event by Cloud Computing Cell (CCC), the technical society of AKGEC — exclusively for 1st Year B.Tech students.",
  specs: [
    {
      index: "01 / FORMAT",
      value: "2-DAY WORKSHOP",
      sub: "Hands-on Cloud & DevOps",
    },
    {
      index: "02 / VENUE",
      value: "CS / IT BLOCK",
      sub: "AKGEC Campus",
    },
    {
      index: "03 / ELIGIBILITY",
      value: "1ST YEAR ONLY",
      sub: "B.Tech Students • AKGEC",
    },
  ],
  about: {
    sectionNumber: "01",
    sectionLabel: "ABOUT THE CELL",
    heading: "Cloud Computing Cell — AKGEC's Technical Society",
    paragraphs: [
      "Cloud Computing Cell (CCC) is a student-run technical society at Ajay Kumar Garg Engineering College (AKGEC) dedicated to cloud infrastructure, Linux, containerization, and modern DevOps workflows.",
      "NIMBUS 3.0 brings together 1st year builders for practical, beginner-friendly sessions and live deployment labs—continuing CCC's legacy of Think, Develop, Deploy.",
    ],
    stats: [
      { value: "140+", label: "MEMBERS" },
      { value: "28+", label: "EVENTS" },
      { value: "3.0", label: "EDITION" },
    ],
  },
  highlights: [
    {
      index: "01",
      title: "Hands-on Cloud & DevOps",
      description:
        "Practical sessions covering Git workflows, containers, and real cloud deployment basics.",
    },
    {
      index: "02",
      title: "Exclusively for 1st Year",
      description:
        "Structured from core fundamentals so 1st year B.Tech students across branches can build from scratch.",
    },
    {
      index: "03",
      title: "OTP Verified Registration",
      description:
        "Auto-generated @akgec.ac.in email with 6-digit OTP verification and instant Registration ID.",
    },
    {
      index: "04",
      title: "Mentor Support & Certificate",
      description:
        "Direct guidance from senior CCC engineers throughout the workshop plus participation certificates.",
    },
  ],
  faqs: [
    {
      question: "Who can register for Nimbus 3.0?",
      answer:
        "NIMBUS 3.0 is open exclusively to 1st year B.Tech students of AKGEC across all engineering branches.",
    },
    {
      question: "How is my AKGEC email generated and verified?",
      answer:
        "Enter your Full Name and Student Number to generate your @akgec.ac.in email, then verify it with the 6-digit OTP sent to your inbox.",
    },
    {
      question: "Do I need prior cloud or DevOps experience?",
      answer:
        "No prior experience is required. Sessions start from fundamentals before moving into hands-on workflows.",
    },
    {
      question: "What should I bring on event day?",
      answer:
        "Bring your college ID card and a charged laptop for the hands-on lab sessions.",
    },
  ],
  contactEmail: "cloudcomputing@akgec.ac.in",
  copyright: "© 2026 CCC AKGEC",
  socials: [
    { label: "WEBSITE", href: "https://www.cccakgec.com/" },
    { label: "GITHUB", href: "https://github.com/cccAKGEC" },
    {
      label: "LINKEDIN",
      href: "https://www.linkedin.com/company/cloud-computing-cell-akgec/",
    },
    { label: "INSTAGRAM", href: "https://www.instagram.com/ccc_akgec/" },
  ],
  payment: {
    amountLabel: "₹100",
    amountInr: 100,
    upiLabel: "Pay using UPI",
    qrTitle: "Scan to Pay",
    whatsappGroupUrl: "",
  },
  eventDetails: {
    dateTitle: "Workshop Dates",
    dateValue: "2-Day Event · Soon",
    venueTitle: "Venue",
    venueValue: "CS / IT Block · AKGEC",
    timeTitle: "Schedule",
    timeValue: "10:00 AM Onwards",
  },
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
] as const;

export const GENDER_OPTIONS = ["Male", "Female", "Other"] as const;

export const RESIDENCE_OPTIONS: readonly {
  value: ResidenceType;
  label: string;
}[] = [
  { value: "hosteller", label: "Hosteller" },
  { value: "day_scholar", label: "Day Scholar" },
] as const;

export const FIXED_ELIGIBLE_YEAR: YearOfStudy = "1st Year";
