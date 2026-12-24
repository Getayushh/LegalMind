"use client";

import { useEffect, useState } from "react";
import { Copy, Download, Mail, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { apiFetch, downloadAuthorizedFile } from "@/lib/api";
import type { Contract, EmailDraft, WorkflowRun } from "@/lib/types";

interface Proposal {
  clause_title: string;
  priority: string;
  page_number?: number | null;
  original_clause: string;
  suggested_clause: string;
  rationale: string;
  policy_reference?: string | null;
  approval_status: string;
}

export default function NegotiationPage() {
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [redlines, setRedlines] = useState<WorkflowRun[]>([]);
  const [emails, setEmails] = useState<EmailDraft[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ type: "error" | "success" | "info"; text: string } | null>(null);

  async function load(cid?: string) {
    setLoading(true);
    try {
      const [cRes, eRes] = await Promise.all([
        apiFetch<{ items: Contract[] }>("/api/v1/contracts/"),
        apiFetch<{ items: EmailDraft[] }>("/api/v1/emails/"),
      ]);
      const list = cRes.items || [];
      setContracts(list);
      setEmails(eRes.items || []);
      const target = cid || selectedId || list[0]?.id || "";
      setSelectedId(target);
      if (target) {
        const rRes = await apiFetch<{ items: WorkflowRun[] }>(`/api/v1/negotiations/${target}/redlines`);
        setRedlines(rRes.items || []);
      }
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load negotiation data." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function generateNegotiation() {
    if (!selectedId) return;
    setBusy(true);
    try {
      const res = await apiFetch<{ workflow: WorkflowRun }>(`/api/v1/negotiations/${selectedId}/generate`, {
        method: "POST",
      });
      setNotice({
        type: "info",
        text: `Negotiation draft created (${res.workflow.status.replace(/_/g, " ")}). Approve in Approval Centre before finalizing.`,
      });
      await load(selectedId);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not generate negotiation." });
    } finally {
      setBusy(false);
    }
  }

  async function exportDocx() {
    if (!selectedId) return;
    try {
      await downloadAuthorizedFile(
        `/api/v1/negotiations/${selectedId}/redline-docx`,
        `legalmind-redline-${selectedId.slice(0, 8)}.docx`
      );
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "DOCX export failed." });
    }
  }

  async function draftEmail() {
    if (!selectedId) return;
    setBusy(true);
    try {
      await apiFetch("/api/v1/emails/draft", {
        method: "POST",
        body: JSON.stringify({ contract_id: selectedId, tone: "professional" }),
      });
      setNotice({ type: "success", text: "Vendor email draft created (draft only — never auto-sent)." });
      await load(selectedId);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Email draft failed." });
    } finally {
      setBusy(false);
    }
  }

  const latest = redlines[0];
  const proposals = ((latest?.output_json || {}).proposals || []) as Proposal[];

  return (
    <AppShell
      title="Negotiation Workspace"
      subtitle="Side-by-side draft redlines & vendor email assistant (all outputs remain drafts pending human review)"
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 mb-6 flex flex-wrap gap-3 items-end">
        <div className="flex-1 min-w-[220px]">
          <label className="text-xs font-medium text-slate-600 block mb-1">Contract</label>
          <select
            value={selectedId}
            onChange={(e) => {
              setSelectedId(e.target.value);
              load(e.target.value);
            }}
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
          >
            {contracts.map((c) => (
              <option key={c.id} value={c.id}>{c.title}</option>
            ))}
          </select>
        </div>
        <button
          onClick={generateNegotiation}
          disabled={busy || !selectedId}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          <Sparkles className="w-3.5 h-3.5" /> Generate Alternatives
        </button>
        <button
          onClick={exportDocx}
          disabled={!selectedId}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
        >
          <Download className="w-3.5 h-3.5" /> Export DOCX Redline
        </button>
        <button
          onClick={draftEmail}
          disabled={busy || !selectedId}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
        >
          <Mail className="w-3.5 h-3.5" /> Draft Vendor Email
        </button>
      </div>

      {loading ? (
        <LoadingRows />
      ) : (
        <div className="space-y-6">
          {proposals.length === 0 ? (
            <EmptyState
              icon={<Sparkles className="w-5 h-5" />}
              title="No negotiation proposals yet"
              description="Run a Contract Review first, then generate policy-aligned replacement clauses here."
            />
          ) : (
            <div className="space-y-4">
              {proposals.map((p, i) => (
                <div key={i} className="bg-white border border-slate-200 rounded-xl overflow-hidden">
                  <div className="px-5 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2">
                      <SeverityBadge level={p.priority} />
                      <span className="text-sm font-semibold text-slate-900">{p.clause_title}</span>
                      {p.page_number && <span className="text-[11px] text-slate-500">Page {p.page_number}</span>}
                    </div>
                    <StatusBadge status={p.approval_status} />
                  </div>
                  <div className="grid md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-slate-200">
                    <div className="p-4 bg-red-50/30">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-red-700 mb-1.5">
                        Original Clause
                      </p>
                      <p className="text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">
                        {p.original_clause || "[Missing clause in original contract]"}
                      </p>
                    </div>
                    <div className="p-4 bg-emerald-50/30">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700 mb-1.5">
                        Proposed Replacement (Draft)
                      </p>
                      <p className="text-xs text-slate-800 leading-relaxed whitespace-pre-wrap">
                        {p.suggested_clause}
                      </p>
                    </div>
                  </div>
                  <div className="px-5 py-3 border-t border-slate-200 text-xs text-slate-600">
                    <strong>Rationale:</strong> {p.rationale}
                    {p.policy_reference && (
                      <span className="ml-2 text-indigo-600">(Playbook: {p.policy_reference})</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <h2 className="text-sm font-bold text-slate-900 mb-3">Saved Email Drafts</h2>
            {emails.length === 0 ? (
              <p className="text-xs text-slate-500">No email drafts generated yet.</p>
            ) : (
              <div className="space-y-3">
                {emails.map((d) => (
                  <div key={d.id} className="border border-slate-200 rounded-lg p-4">
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <p className="text-sm font-semibold text-slate-900">{d.subject}</p>
                      <button
                        onClick={() => {
                          navigator.clipboard.writeText(`Subject: ${d.subject}\n\n${d.body}`);
                          setNotice({ type: "success", text: "Email draft copied to clipboard." });
                        }}
                        className="inline-flex items-center gap-1 text-xs text-indigo-600 hover:underline"
                      >
                        <Copy className="w-3.5 h-3.5" /> Copy
                      </button>
                    </div>
                    <pre className="text-xs text-slate-700 whitespace-pre-wrap font-sans leading-relaxed bg-slate-50 p-3 rounded-lg">
                      {d.body}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
