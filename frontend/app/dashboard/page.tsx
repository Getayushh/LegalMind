"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckSquare,
  Clock,
  FileText,
  RefreshCw,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, KpiCard, LoadingRows, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { DashboardSummary } from "@/lib/types";

const RISK_COLORS: Record<string, string> = {
  critical: "#dc2626",
  high: "#ea580c",
  medium: "#d97706",
  low: "#059669",
  informational: "#64748b",
};

export default function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const res = await apiFetch<DashboardSummary>("/api/v1/admin/dashboard-summary");
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not load dashboard metrics.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const riskChartData = data
    ? Object.entries(data.risk_distribution)
        .filter(([, v]) => v > 0)
        .map(([name, value]) => ({ name, value, fill: RISK_COLORS[name] || "#64748b" }))
    : [];

  return (
    <AppShell
      title="Legal Operations Dashboard"
      subtitle="Live metrics from your organization database"
      actions={
        <div className="flex items-center gap-2">
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
          <Link
            href="/contracts"
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
          >
            Upload Contract
          </Link>
        </div>
      }
    >
      {error && (
        <div className="mb-5">
          <AlertBanner type="error" message={error} onClose={() => setError("")} />
        </div>
      )}

      {loading && !data ? (
        <LoadingRows count={5} />
      ) : data ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <KpiCard
              label="Total Contracts"
              value={data.kpis.total_contracts}
              icon={<FileText className="w-4 h-4" />}
            />
            <KpiCard
              label="Awaiting Review"
              value={data.kpis.awaiting_review}
              icon={<Clock className="w-4 h-4" />}
              tone="accent"
            />
            <KpiCard
              label="High-Risk Contracts"
              value={data.kpis.high_risk_contracts}
              icon={<AlertTriangle className="w-4 h-4" />}
              tone="danger"
            />
            <KpiCard
              label="Pending Approvals"
              value={data.kpis.pending_approvals}
              icon={<CheckSquare className="w-4 h-4" />}
              tone="warn"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <KpiCard
              label="Upcoming Renewals"
              value={data.kpis.upcoming_renewals}
              icon={<CalendarClock className="w-4 h-4" />}
            />
            <KpiCard
              label="Upcoming Obligations"
              value={data.kpis.upcoming_obligations}
              icon={<CalendarClock className="w-4 h-4" />}
              tone="accent"
            />
            <KpiCard
              label="Overdue Tasks"
              value={data.kpis.overdue_obligations}
              icon={<AlertTriangle className="w-4 h-4" />}
              tone="danger"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-4">Verified Findings by Severity</h2>
              {riskChartData.length === 0 ? (
                <p className="text-xs text-slate-500 py-14 text-center">
                  No verified risk findings yet. Run an Autonomous Contract Review to populate this chart.
                </p>
              ) : (
                <ResponsiveContainer width="100%" height={230}>
                  <PieChart>
                    <Pie data={riskChartData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={3}>
                      {riskChartData.map((entry) => (
                        <Cell key={entry.name} fill={entry.fill} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-4">Risk Severity Counts</h2>
              {riskChartData.length === 0 ? (
                <p className="text-xs text-slate-500 py-14 text-center">
                  Upload and review a contract to see clause severity breakdowns.
                </p>
              ) : (
                <ResponsiveContainer width="100%" height={230}>
                  <BarChart data={riskChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#64748b" }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} />
                    <Tooltip />
                    <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                      {riskChartData.map((entry) => (
                        <Cell key={entry.name} fill={entry.fill} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-indigo-600" />
                <h2 className="text-sm font-semibold text-slate-900">Recent Agent Executions</h2>
              </div>
              <Link href="/agent-activity" className="text-xs font-medium text-indigo-600 hover:underline inline-flex items-center gap-1">
                View all <ArrowRight className="w-3 h-3" />
              </Link>
            </div>
            {data.recent_workflows.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">
                No workflows executed yet. Upload a contract and start a review.
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {data.recent_workflows.map((wf) => (
                  <Link
                    key={wf.id}
                    href={`/agent-activity?workflow=${wf.id}`}
                    className="flex items-center justify-between px-5 py-3.5 hover:bg-slate-50 transition-colors"
                  >
                    <div>
                      <p className="text-sm font-medium text-slate-900">
                        {wf.workflow_type.replace(/_/g, " ")}
                      </p>
                      <p className="text-xs text-slate-500">
                        Step: {wf.current_step || "start"} · {wf.started_at ? new Date(wf.started_at).toLocaleString() : ""}
                      </p>
                    </div>
                    <StatusBadge status={wf.status} />
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        <EmptyState
          icon={<FileText className="w-5 h-5" />}
          title="Backend unavailable"
          description="Verify your FastAPI server is running and NEXT_PUBLIC_API_URL is configured."
        />
      )}
    </AppShell>
  );
}
