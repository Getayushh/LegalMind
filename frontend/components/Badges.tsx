"use client";

import React from "react";

export function SeverityBadge({ level }: { level?: string | null }) {
  const normalized = (level || "unknown").toLowerCase();
  const styles: Record<string, string> = {
    critical: "bg-red-50 text-red-700 border-red-200",
    high: "bg-orange-50 text-orange-700 border-orange-200",
    medium: "bg-amber-50 text-amber-700 border-amber-200",
    low: "bg-emerald-50 text-emerald-700 border-emerald-200",
    informational: "bg-slate-50 text-slate-600 border-slate-200",
    unknown: "bg-slate-50 text-slate-500 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold uppercase tracking-wide border ${
        styles[normalized] || styles.unknown
      }`}
    >
      {normalized}
    </span>
  );
}

export function StatusBadge({ status }: { status?: string | null }) {
  const normalized = (status || "pending").toLowerCase();
  const styles: Record<string, string> = {
    completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
    approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
    verified: "bg-emerald-50 text-emerald-700 border-emerald-200",
    reviewed: "bg-indigo-50 text-indigo-700 border-indigo-200",
    parsed: "bg-sky-50 text-sky-700 border-sky-200",
    running: "bg-indigo-50 text-indigo-700 border-indigo-200",
    waiting_for_approval: "bg-amber-50 text-amber-700 border-amber-200",
    waiting_approval: "bg-amber-50 text-amber-700 border-amber-200",
    pending: "bg-amber-50 text-amber-700 border-amber-200",
    due_soon: "bg-amber-50 text-amber-700 border-amber-200",
    needs_verification: "bg-amber-50 text-amber-700 border-amber-200",
    downgraded: "bg-orange-50 text-orange-700 border-orange-200",
    overdue: "bg-red-50 text-red-700 border-red-200",
    failed: "bg-red-50 text-red-700 border-red-200",
    rejected: "bg-red-50 text-red-700 border-red-200",
    cancelled: "bg-slate-100 text-slate-600 border-slate-200",
    draft: "bg-slate-100 text-slate-700 border-slate-200",
    upcoming: "bg-sky-50 text-sky-700 border-sky-200",
    archived: "bg-slate-100 text-slate-500 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border ${
        styles[normalized] || styles.draft
      }`}
    >
      {normalized.replace(/_/g, " ")}
    </span>
  );
}

export function KpiCard({
  label,
  value,
  sub,
  icon,
  tone = "default",
}: {
  label: string;
  value: string | number;
  sub?: string;
  icon: React.ReactNode;
  tone?: "default" | "danger" | "warn" | "accent";
}) {
  const valueTone = {
    default: "text-slate-900",
    danger: "text-red-600",
    warn: "text-amber-600",
    accent: "text-indigo-600",
  }[tone];

  return (
    <div className="bg-white border border-slate-200/80 rounded-xl p-5 shadow-xs hover:shadow-sm transition-shadow">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">
          {label}
        </span>
        <span className="text-slate-400">{icon}</span>
      </div>
      <div className={`text-2xl font-bold tracking-tight ${valueTone}`}>{value}</div>
      {sub && <p className="text-xs text-slate-500 mt-1">{sub}</p>}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="bg-white border border-dashed border-slate-300 rounded-xl p-12 text-center">
      <div className="mx-auto mb-3 w-11 h-11 rounded-full bg-slate-100 text-slate-500 flex items-center justify-center">
        {icon}
      </div>
      <h3 className="text-sm font-semibold text-slate-900 mb-1">{title}</h3>
      <p className="text-xs text-slate-500 max-w-md mx-auto mb-5 leading-relaxed">
        {description}
      </p>
      {action}
    </div>
  );
}

export function LoadingRows({ count = 4 }: { count?: number }) {
  return (
    <div className="space-y-3 animate-pulse">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="h-14 bg-slate-100 rounded-lg border border-slate-200/60" />
      ))}
    </div>
  );
}

export function AlertBanner({
  type = "info",
  message,
  onClose,
}: {
  type?: "info" | "error" | "success" | "warning";
  message: string;
  onClose?: () => void;
}) {
  const styles = {
    info: "bg-indigo-50 border-indigo-200 text-indigo-800",
    error: "bg-red-50 border-red-200 text-red-800",
    success: "bg-emerald-50 border-emerald-200 text-emerald-800",
    warning: "bg-amber-50 border-amber-200 text-amber-800",
  }[type];
  return (
    <div className={`border rounded-lg px-4 py-3 text-xs flex items-center justify-between gap-3 ${styles}`}>
      <span>{message}</span>
      {onClose && (
        <button onClick={onClose} className="font-semibold opacity-70 hover:opacity-100">
          Dismiss
        </button>
      )}
    </div>
  );
}
