"use client";

import { useEffect, useState } from "react";
import { CalendarClock, CheckCircle2, Play } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { Contract, Obligation } from "@/lib/types";

export default function ObligationsPage() {
  const [items, setItems] = useState<Obligation[]>([]);
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [selectedContract, setSelectedContract] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ type: "error" | "success" | "info"; text: string } | null>(null);

  async function load(st = statusFilter) {
    setLoading(true);
    try {
      const qs = st ? `?status=${encodeURIComponent(st)}` : "";
      const [oRes, cRes] = await Promise.all([
        apiFetch<{ items: Obligation[] }>(`/api/v1/obligations/${qs}`),
        apiFetch<{ items: Contract[] }>("/api/v1/contracts/"),
      ]);
      setItems(oRes.items || []);
      setContracts(cRes.items || []);
      if (!selectedContract && cRes.items?.length) setSelectedContract(cRes.items[0].id);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load obligations." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function extractObligations() {
    if (!selectedContract) return;
    setBusy(true);
    try {
      const res = await apiFetch<{ status: string }>(`/api/v1/obligations/extract/${selectedContract}`, {
        method: "POST",
      });
      setNotice({
        type: "info",
        text: `Obligation extraction workflow (${res.status}). Approve proposed tasks in Approval Centre.`,
      });
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Extraction failed." });
    } finally {
      setBusy(false);
    }
  }

  async function complete(id: string) {
    try {
      await apiFetch(`/api/v1/obligations/${id}/complete`, { method: "POST" });
      setNotice({ type: "success", text: "Obligation marked completed." });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not complete obligation." });
    }
  }

  return (
    <AppShell
      title="Obligations & Deadlines"
      subtitle="Post-signing obligation monitoring (checked on dashboard load & optional scheduled trigger)"
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 mb-5 flex flex-wrap gap-3 items-end">
        <div className="flex-1 min-w-[200px]">
          <label className="text-xs font-medium text-slate-600 block mb-1">Extract from Contract</label>
          <select
            value={selectedContract}
            onChange={(e) => setSelectedContract(e.target.value)}
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
          >
            {contracts.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </div>
        <button
          onClick={extractObligations}
          disabled={busy || !selectedContract}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          <Play className="w-3.5 h-3.5" /> Extract Obligations
        </button>
        <div>
          <label className="text-xs font-medium text-slate-600 block mb-1">Filter Status</label>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              load(e.target.value);
            }}
            className="px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
          >
            <option value="">All</option>
            <option value="overdue">Overdue</option>
            <option value="due_soon">Due Soon</option>
            <option value="upcoming">Upcoming</option>
            <option value="needs_verification">Needs Verification</option>
            <option value="completed">Completed</option>
          </select>
        </div>
      </div>

      {loading ? (
        <LoadingRows />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<CalendarClock className="w-5 h-5" />}
          title="No obligations tracked yet"
          description="Select a contract above and run the Obligation Monitoring agent to extract payment, renewal, and notice deadlines."
        />
      ) : (
        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="px-5 py-3">Obligation</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Due Date</th>
                <th className="px-4 py-3">Reminder</th>
                <th className="px-4 py-3">Priority</th>
                <th className="px-4 py-3">Verification</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {items.map((ob) => (
                <tr key={ob.id} className="hover:bg-slate-50/70">
                  <td className="px-5 py-3.5">
                    <p className="font-semibold text-slate-900">{ob.title}</p>
                    <p className="text-slate-500 mt-0.5">
                      {ob.responsible_party || "Owner TBD"}
                      {ob.source_page ? ` · Page ${ob.source_page}` : ""}
                    </p>
                  </td>
                  <td className="px-4 py-3.5 capitalize text-slate-600">{ob.category.replace(/_/g, " ")}</td>
                  <td className="px-4 py-3.5 font-medium text-slate-800">{ob.due_date || "TBD"}</td>
                  <td className="px-4 py-3.5 text-slate-600">{ob.reminder_date || "—"}</td>
                  <td className="px-4 py-3.5"><SeverityBadge level={ob.priority} /></td>
                  <td className="px-4 py-3.5"><StatusBadge status={ob.verification_status} /></td>
                  <td className="px-4 py-3.5"><StatusBadge status={ob.status} /></td>
                  <td className="px-5 py-3.5 text-right">
                    {ob.status !== "completed" ? (
                      <button
                        onClick={() => complete(ob.id)}
                        className="inline-flex items-center gap-1 text-emerald-700 hover:underline font-medium"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Complete
                      </button>
                    ) : (
                      <span className="text-slate-400">Done</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </AppShell>
  );
}
