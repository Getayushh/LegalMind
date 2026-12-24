"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowRight,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  FileDiff,
  Scale,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

const modules = [
  {
    icon: Scale,
    title: "Autonomous Contract Review",
    desc: "Stateful LangGraph workflows classify contracts, extract page-cited clauses, apply company playbooks, and verify quoted evidence.",
  },
  {
    icon: Sparkles,
    title: "Negotiation & Redline Drafts",
    desc: "Compare unfavorable clauses side by side with policy-aligned alternatives and export clearly labeled DOCX redline drafts.",
  },
  {
    icon: CalendarClock,
    title: "Obligation Monitoring",
    desc: "Extract payment windows, renewals, and termination notice periods with deterministic deadline calculations and reminders.",
  },
  {
    icon: FileDiff,
    title: "Version Comparison",
    desc: "Match normalized headings across contract revisions and surface substantive financial, liability, and date changes.",
  },
  {
    icon: BookOpen,
    title: "Company Playbook Memory",
    desc: "Maintain versioned, organization-scoped policies separating approved rules from AI-generated draft suggestions.",
  },
  {
    icon: ShieldCheck,
    title: "Human-in-the-Loop Approvals",
    desc: "LangGraph interrupts pause execution before consequential actions and resume only after authorized reviewer sign-off.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <nav className="sticky top-0 z-40 bg-white/90 backdrop-blur border-b border-slate-200">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-slate-900 text-white flex items-center justify-center">
              <Scale className="w-4 h-4" />
            </div>
            <span className="font-bold text-base tracking-tight">
              LegalMind <span className="text-indigo-600">2.0</span>
            </span>
          </div>
          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="text-sm font-medium text-slate-600 hover:text-slate-900 px-3 py-2"
            >
              Sign in
            </Link>
            <Link
              href="/signup"
              className="text-sm font-semibold bg-slate-900 hover:bg-slate-800 text-white px-4 py-2 rounded-lg transition-colors"
            >
              Get started
            </Link>
          </div>
        </div>
      </nav>

      <section className="pt-20 pb-16 px-6 max-w-5xl mx-auto text-center">
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
        >
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 px-3 py-1 rounded-full mb-6">
            <Activity className="w-3.5 h-3.5" />
            Agentic Contract Lifecycle Management
          </span>
          <h1 className="text-4xl md:text-6xl font-bold tracking-tight text-slate-900 leading-tight mb-5">
            From Contract Understanding
            <br />
            to <span className="text-indigo-600">Autonomous Operations</span>
          </h1>
          <p className="text-base md:text-lg text-slate-600 max-w-2xl mx-auto mb-8 leading-relaxed">
            Review vendor agreements against your company playbook, verify every cited clause,
            negotiate redline drafts, track post-signing obligations, and maintain full human
            approval control with auditable LangGraph workflows.
          </p>
          <div className="flex items-center justify-center gap-3 flex-wrap">
            <Link
              href="/signup"
              className="inline-flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-6 py-3 rounded-lg text-sm font-semibold transition-colors"
            >
              Open Legal Workspace <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/login"
              className="inline-flex items-center gap-2 bg-white hover:bg-slate-100 border border-slate-300 text-slate-700 px-6 py-3 rounded-lg text-sm font-semibold transition-colors"
            >
              Sign in
            </Link>
          </div>
          <div className="mt-8 flex items-center justify-center gap-6 flex-wrap text-xs text-slate-500">
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Evidence-verified findings
            </span>
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Human-in-the-loop pause/resume
            </span>
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Synthetic-data free-tier ready
            </span>
          </div>
        </motion.div>
      </section>

      <section className="max-w-6xl mx-auto px-6 pb-20">
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-5">
          {modules.map(({ icon: Icon, title, desc }, i) => (
            <motion.div
              key={title}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.08 + i * 0.05 }}
              className="bg-white border border-slate-200 rounded-xl p-6 hover:border-indigo-200 transition-colors"
            >
              <div className="w-9 h-9 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center mb-4">
                <Icon className="w-4 h-4" />
              </div>
              <h3 className="text-sm font-semibold text-slate-900 mb-2">{title}</h3>
              <p className="text-xs text-slate-600 leading-relaxed">{desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      <footer className="border-t border-slate-200 bg-white py-6 px-6 text-center text-xs text-slate-500">
        LegalMind 2.0 is a portfolio demonstration using synthetic contracts. Not legal advice. Do not upload privileged or confidential documents on free-tier AI deployments.
      </footer>
    </div>
  );
}
