"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Play, Printer, Scale } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { apiFetch, escapeHtml } from "@/lib/api";
import type { Contract, ReviewFinding, WorkflowRun } from "@/lib/types";

export default function ReviewsPage() {
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [selectedContractId, setSelectedContractId] = useState("");
  const [selectedWorkflow, setSelectedWorkflow] = useState<WorkflowRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [notice, setNotice] = useState<{ type: "error" | "success" | "info"; text: string } | null>(null);

  async function load() {
    setLoading(true);
    try {
      const [cRes, wRes] = await Promise.all([
        apiFetch<{ items: Contract[] }>("/api/v1/contracts/"),
        apiFetch<{ items: WorkflowRun[] }>("/api/v1/agent/workflows"),
      ]);
      setContracts(cRes.items || []);
      const reviews = (wRes.items || []).filter((w) => w.workflow_type === "contract_review");
      setWorkflows(reviews);
      if (!selectedContractId && cRes.items?.length) setSelectedContractId(cRes.items[0].id);
      if (reviews.length && !selectedWorkflow) setSelectedWorkflow(reviews[0]);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load review data." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function startReview() {
    if (!selectedContractId) return;
    setRunning(true);
    setNotice(null);
    try {
      const res = await apiFetch<{ workflow: WorkflowRun }>("/api/v1/reviews/", {
        method: "POST",
        body: JSON.stringify({ contract_id: selectedContractId, prevent_duplicate: false }),
      });
      setSelectedWorkflow(res.workflow);
      setNotice({
        type: "info",
        text: `Workflow ${res.workflow.status.replace(/_/g, " ")}. ${
          res.workflow.status === "waiting_for_approval"
            ? "Paused at Human-in-the-Loop Approval! Open Approval Centre to approve or reject."
            : ""
        }`,
      });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Review failed." });
    } finally {
      setRunning(false);
    }
  }

  function printSafeReport(wf: WorkflowRun) {
    const report = wf.output_json as Record<string, unknown>;
    const overview = (report.contract_overview || {}) as Record<string, string>;
    const riskSummary = (report.risk_summary || {}) as { overall_risk?: string; total_findings?: number };
    const allFindings = [
      ...((report.critical_findings as ReviewFinding[]) || []),
      ...((report.high_priority_findings as ReviewFinding[]) || []),
      ...((report.medium_and_low_findings as ReviewFinding[]) || []),
    ];

    const w = window.open("", "_blank");
    if (!w) return;
    const rows = allFindings
      .map(
        (f) => `
        <div style="border:1px solid #e2e8f0;padding:12px;border-radius:6px;margin-bottom:10px">
          <div><strong>${escapeHtml(f.severity.toUpperCase())}</strong> — ${escapeHtml(f.category)} ${f.page_number ? `(Page ${f.page_number})` : ""}</div>
          <p style="font-size:12px;margin:6px 0">${escapeHtml(f.description)}</p>
          ${f.evidence_text ? `<blockquote style="font-size:11px;color:#475569;border-left:2px solid #6366f1;padding-left:8px">${escapeHtml(f.evidence_text)}</blockquote>` : ""}
          <p style="font-size:11px;color:#047857">Suggested: ${escapeHtml(f.suggested_action)}</p>
        </div>`
      )
      .join("");

    w.document.write(`<!doctype html><html><head><title>LegalMind Review Report</title></head>
      <body style="font-family:system-ui,sans-serif;max-width:800px;margin:32px auto;color:#0f172a">
        <h1>Contract Review Report</h1>
        <p>${escapeHtml(overview.title || "Contract")} | Overall Risk: <strong>${escapeHtml(riskSummary.overall_risk || "N/A")}</strong></p>
        <p style="font-size:11px;color:#9a3412">Automated analysis support only — not legal advice.</p>
        <hr style="margin:16px 0"/>
        ${rows || "<p>Report pending approval or no findings.</p>"}
      </body></html>`);
    w.document.close();
    w.print();
  }

  const report = (selectedWorkflow?.output_json || {}) as Record<string, unknown>;
  const riskSummary = (report.risk_summary || {}) as { overall_risk?: string; total_findings?: number; counts?: Record<string, number> };
  const combinedFindings = [
    ...((report.critical_findings as ReviewFinding[]) || []),
    ...((report.high_priority_findings as ReviewFinding[]) || []),
    ...((report.medium_and_low_findings as ReviewFinding[]) || []),
  ];

  return (
    <AppShell
      title="Autonomous Contract Review"
      subtitle="Stateful LangGraph workflow with policy comparison, evidence verification & human approval"
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 mb-6 flex flex-col sm:flex-row gap-3 items-stretch sm:items-end">
        <div className="flex-1">
          <label className="text-xs font-medium text-slate-600 block mb-1">Select Contract</label>
          <select
            value={selectedContractId}
            onChange={(e) => setSelectedContractId(e.target.value)}
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
          >
            {contracts.length === 0 && <option value="">No contracts uploaded</option>}
            {contracts.map((c) => (
              <option key={c.id} value={c.id}>{c.title}</option>
            ))}
          </select>
        </div>
        <button
          onClick={startReview}
          disabled={running || !selectedContractId}
          className="inline-flex items-center justify-center gap-2 px-5 py-2.5 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          <Play className="w-3.5 h-3.5" />
          {running ? "Running Review Graph..." : "Run Review Agent"}
        </button>
      </div>

      {loading ? (
        <LoadingRows />
      ) : workflows.length === 0 ? (
        <EmptyState
          icon={<Scale className="w-5 h-5" />}
          title="No contract reviews run yet"
          description="Select an uploaded contract above and launch the LangGraph Contract Review Agent."
        />
      ) : (
        <div className="grid lg:grid-cols-3 gap-5">
          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase tracking-wider">
              Review Runs
            </div>
            <div className="divide-y divide-slate-100">
              {workflows.map((wf) => (
                <button
                  key={wf.id}
                  onClick={() => setSelectedWorkflow(wf)}
                  className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${
                    selectedWorkflow?.id === wf.id ? "bg-indigo-50/70" : ""
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900 truncate">
                      {wf.id.slice(0, 8)}…
                    </span>
                    <StatusBadge status={wf.status} />
                  </div>
                  <p className="text-[11px] text-slate-500 mt-1">
                    Step: {wf.current_step} · {wf.started_at ? new Date(wf.started_at).toLocaleString() : ""}
                  </p>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5">
            {selectedWorkflow && (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3 flex-wrap">
                  <div>
                    <h2 className="text-base font-bold text-slate-900">Review Report</h2>
                    <div className="flex items-center gap-2 mt-1">
                      <StatusBadge status={selectedWorkflow.status} />
                      {riskSummary.overall_risk && <SeverityBadge level={riskSummary.overall_risk} />}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {selectedWorkflow.status === "waiting_for_approval" && (
                      <Link
                        href="/approvals"
                        className="px-3 py-1.5 text-xs font-semibold bg-amber-500 text-white rounded-lg hover:bg-amber-600"
                      >
                        Go to Approval Centre
                      </Link>
                    )}
                    <button
                      onClick={() => printSafeReport(selectedWorkflow)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
                    >
                      <Printer className="w-3.5 h-3.5" /> Print Report
                    </button>
                  </div>
                </div>

                {selectedWorkflow.status === "waiting_for_approval" ? (
                  <AlertBanner
                    type="warning"
                    message="This LangGraph workflow is paused at the Human Review interrupt. Approve or reject it in the Approval Centre to finalize and persist the report."
                  />
                ) : combinedFindings.length === 0 ? (
                  <p className="text-xs text-slate-500 py-8 text-center">
                    No findings in this report yet.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {combinedFindings.map((f, i) => (
                      <div key={i} className="border border-slate-200 rounded-lg p-4">
                        <div className="flex items-center justify-between gap-2 mb-1.5 flex-wrap">
                          <div className="flex items-center gap-2">
                            <SeverityBadge level={f.severity} />
                            <span className="text-sm font-semibold text-slate-900 capitalize">
                              {f.category.replace(/_/g, " ")}
                            </span>
                          </div>
                          <div className="flex items-center gap-2">
                            {f.page_number && (
                              <span className="text-[11px] bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded">
                                Page {f.page_number}
                              </span>
                            )}
                            <StatusBadge status={f.verification_status} />
                          </div>
                        </div>
                        <p className="text-xs text-slate-700 mb-2">{f.description}</p>
                        {f.evidence_text && (
                          <blockquote className="text-[11px] bg-slate-50 border-l-2 border-indigo-400 px-3 py-1.5 text-slate-600 italic mb-2">
                            &ldquo;{f.evidence_text}&rdquo;
                          </blockquote>
                        )}
                        <p className="text-xs text-emerald-700">
                          <strong>Recommendation:</strong> {f.suggested_action}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
