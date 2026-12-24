"use client";

import { useEffect, useState } from "react";
import { FileDiff } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, SeverityBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { Contract, WorkflowRun } from "@/lib/types";

interface DiffItem {
  change_type: string;
  clause_title: string;
  original_text: string;
  revised_text: string;
  original_page?: number | null;
  revised_page?: number | null;
  change_categories: string[];
}

export default function ComparisonPage() {
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [origId, setOrigId] = useState("");
  const [revId, setRevId] = useState("");
  const [result, setResult] = useState<WorkflowRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<{ items: Contract[] }>("/api/v1/contracts/")
      .then((res) => {
        const list = res.items || [];
        setContracts(list);
        if (list.length >= 1) setOrigId(list[0].id);
        if (list.length >= 2) setRevId(list[1].id);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load contracts."));
  }, []);

  async function runCompare() {
    if (!origId || !revId) return;
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch<{ workflow: WorkflowRun }>("/api/v1/comparisons/", {
        method: "POST",
        body: JSON.stringify({ original_contract_id: origId, revised_contract_id: revId }),
      });
      setResult(res.workflow);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Comparison failed.");
    } finally {
      setBusy(false);
    }
  }

  const out = (result?.output_json || {}) as {
    summary?: Record<string, number>;
    diffs?: DiffItem[];
    policy_impacts?: { clause_title: string; impact_severity: string; change_type: string }[];
  };

  return (
    <AppShell
      title="Contract Comparison"
      subtitle="Normalized heading matching & deterministic line-level diff across agreement versions"
    >
      {error && (
        <div className="mb-4">
          <AlertBanner type="error" message={error} onClose={() => setError("")} />
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 mb-6 grid md:grid-cols-3 gap-4 items-end">
        <div>
          <label className="text-xs font-medium text-slate-600 block mb-1">Original Version</label>
          <select value={origId} onChange={(e) => setOrigId(e.target.value)} className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white">
            {contracts.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </div>
        <div>
          <label className="text-xs font-medium text-slate-600 block mb-1">Revised Version</label>
          <select value={revId} onChange={(e) => setRevId(e.target.value)} className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white">
            {contracts.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </div>
        <button
          onClick={runCompare}
          disabled={busy || !origId || !revId}
          className="inline-flex items-center justify-center gap-2 px-5 py-2.5 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          <FileDiff className="w-3.5 h-3.5" />
          {busy ? "Comparing..." : "Compare Versions"}
        </button>
      </div>

      {!result ? (
        <EmptyState
          icon={<FileDiff className="w-5 h-5" />}
          title="Select two agreements to compare"
          description="Detect added, removed, and modified clauses without confusing numbering shifts for substantive changes."
        />
      ) : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {Object.entries(out.summary || {}).map(([k, v]) => (
              <div key={k} className="bg-white border border-slate-200 rounded-lg p-4 text-center">
                <p className="text-2xl font-bold text-slate-900">{v}</p>
                <p className="text-xs uppercase tracking-wider text-slate-500 mt-1">{k}</p>
              </div>
            ))}
          </div>

          <div className="space-y-3">
            {(out.diffs || [])
              .filter((d) => d.change_type !== "unchanged")
              .map((d, i) => {
                const impact = out.policy_impacts?.find((p) => p.clause_title === d.clause_title);
                return (
                  <div key={i} className="bg-white border border-slate-200 rounded-xl overflow-hidden">
                    <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-bold uppercase text-indigo-700">{d.change_type}</span>
                        <span className="text-sm font-semibold text-slate-900">{d.clause_title}</span>
                      </div>
                      {impact && <SeverityBadge level={impact.impact_severity} />}
                    </div>
                    <div className="grid md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-slate-200 text-xs">
                      <div className="p-4 bg-red-50/20">
                        <p className="text-[10px] font-semibold uppercase text-red-700 mb-1">
                          Original {d.original_page ? `(Page ${d.original_page})` : ""}
                        </p>
                        <p className="whitespace-pre-wrap text-slate-700">{d.original_text || "—"}</p>
                      </div>
                      <div className="p-4 bg-emerald-50/20">
                        <p className="text-[10px] font-semibold uppercase text-emerald-700 mb-1">
                          Revised {d.revised_page ? `(Page ${d.revised_page})` : ""}
                        </p>
                        <p className="whitespace-pre-wrap text-slate-800">{d.revised_text || "—"}</p>
                      </div>
                    </div>
                  </div>
                );
              })}
          </div>
        </div>
      )}
    </AppShell>
  );
}
