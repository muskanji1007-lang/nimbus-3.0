import type { YearOfStudy } from "@/types/registration";

export const EVENT_CONFIG = {
  organization: "CLOUD COMPUTING CELL, AKGEC",
  shortOrg: "CCC, AKGEC",
  tagline: "THINK · DEVELOP · DEPLOY",
  websiteUrl: "https://www.cccakgec.com/",
  eventName: "NIMBUS 3.0",
  eventCode: "CCC-NMB-3.0",
  heroSubtitle:
    "Annual flagship technical workshop & hands-on engineering event by Cloud Computing Cell (CCC), the technical society of AKGEC.",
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
      index: "03 / ENTRY",
      value: "SOLO PASS",
      sub: "Open for AKGEC Students",
    },
  ],
  about: {
    sectionNumber: "01",
    sectionLabel: "ABOUT THE CELL",
    heading: "Cloud Computing Cell — AKGEC's Technical Society",
    paragraphs: [
      "Cloud Computing Cell (CCC) is a student-run technical society at Ajay Kumar Garg Engineering College (AKGEC) dedicated to cloud infrastructure, Linux, containerization, and modern DevOps workflows.",
      "NIMBUS 3.0 brings together curious builders for practical, beginner-friendly sessions and live deployment labs—continuing CCC's legacy of Think, Develop, Deploy.",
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
      title: "Beginner Friendly",
      description:
        "Structured from core concepts to live practice so 1st, 2nd, and 3rd year students can follow along.",
    },
    {
      index: "03",
      title: "Solo Registration Pass",
      description:
        "Individual registration with an instant digital Pass ID generated upon form submission.",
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
        "All AKGEC students across branches and years are welcome to register individually.",
    },
    {
      question: "Do I need prior cloud or DevOps experience?",
      answer:
        "No prior experience is required. Sessions start from fundamentals before moving into hands-on workflows.",
    },
    {
      question: "How do I get my registration pass?",
      answer:
        "Click Register to open the registration form. Submitting your details generates your Pass ID right away.",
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
    { label: "LINKEDIN", href: "https://www.linkedin.com" },
    { label: "INSTAGRAM", href: "https://www.instagram.com" },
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
