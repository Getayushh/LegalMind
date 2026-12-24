"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  CalendarClock,
  ExternalLink,
  Mail,
  Scale,
  Send,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { RichAnswer } from "@/components/RichAnswer";
import { API_BASE_URL, apiFetch } from "@/lib/api";
import type { ClauseItem, Contract, ReviewFinding } from "@/lib/types";

interface ContractDetailResponse {
  contract: Contract;
  signed_url?: string | null;
  clauses: ClauseItem[];
  versions: { id: string; version_number: number; filename?: string; uploaded_at?: string }[];
  findings: ReviewFinding[];
}

export default function ContractWorkspacePage() {
  const params = useParams();
  const router = useRouter();
  const contractId = String(params.id || "");
  const [data, setData] = useState<ContractDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<"clauses" | "findings" | "qa" | "investigate" | "versions">("clauses");
  const [notice, setNotice] = useState<{ type: "error" | "success" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<{ answer: string; provider?: string; sources: { section_title: string; page_number: number; score: number }[] } | null>(null);

  const [invQuestion, setInvQuestion] = useState("");
  const [invResult, setInvResult] = useState<{
    workflow_id: string;
    answer: string;
    provider: string;
    turns_used: number;
    tool_trace: { turn: number; tool_name: string; args: Record<string, unknown>; status: string; result_preview: string }[];
    verified_citations: { quote: string; verified: boolean; actual_page?: number | null }[];
    rate_limit?: { limit_per_minute: number; remaining: number };
  } | null>(null);

  async function load() {
    setLoading(true);
    try {
      const res = await apiFetch<ContractDetailResponse>(`/api/v1/contracts/${contractId}`);
      setData(res);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not load contract." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (contractId) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contractId]);

  async function launchReview() {
    setBusy(true);
    try {
      const res = await apiFetch<{ workflow_id: string; status: string }>("/api/v1/reviews/", {
        method: "POST",
        body: JSON.stringify({ contract_id: contractId }),
      });
      setNotice({
        type: "info",
        text: `Review workflow started (${res.status}). Check Approval Centre or Agent Activity.`,
      });
      router.push(`/reviews?workflow=${res.workflow_id}`);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not start review." });
    } finally {
      setBusy(false);
    }
  }

  async function launchObligations() {
    setBusy(true);
    try {
      const res = await apiFetch<{ workflow_id: string; status: string }>(
        `/api/v1/obligations/extract/${contractId}`,
        { method: "POST" }
      );
      setNotice({
        type: "success",
        text: `Obligation extraction workflow (${res.status}). Approve tasks in Approval Centre.`,
      });
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Obligation extraction failed." });
    } finally {
      setBusy(false);
    }
  }

  async function draftEmail() {
    setBusy(true);
    try {
      await apiFetch("/api/v1/emails/draft", {
        method: "POST",
        body: JSON.stringify({ contract_id: contractId, tone: "professional" }),
      });
      setNotice({ type: "success", text: "Draft email saved in Negotiation Workspace (never auto-sent)." });
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Email draft failed." });
    } finally {
      setBusy(false);
    }
  }

  async function handleAsk(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setBusy(true);
    try {
      const res = await apiFetch<typeof answer>(`/api/v1/contracts/${contractId}/ask`, {
        method: "POST",
        body: JSON.stringify({ question }),
      });
      setAnswer(res);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Q&A request failed." });
    } finally {
      setBusy(false);
    }
  }

  async function handleInvestigate(e: React.FormEvent) {
    e.preventDefault();
    if (!invQuestion.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      const res = await apiFetch<NonNullable<typeof invResult>>(
        `/api/v1/contracts/${contractId}/investigate`,
        { method: "POST", body: JSON.stringify({ question: invQuestion }) }
      );
      setInvResult(res);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Investigation failed." });
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <AppShell title="Contract Workspace">
        <LoadingRows count={5} />
      </AppShell>
    );
  }

  if (!data) {
    return (
      <AppShell title="Contract Workspace">
        <AlertBanner type="error" message={notice?.text || "Contract not found."} />
      </AppShell>
    );
  }

  const c = data.contract;
  const docHref = data.signed_url
    ? data.signed_url.startsWith("http")
      ? data.signed_url
      : `${API_BASE_URL}${data.signed_url}`
    : null;

  return (
    <AppShell
      title={c.title}
      subtitle={`${c.contract_type.replace(/_/g, " ")} · ${c.page_count} page(s) · ${c.counterparty || "Counterparty unknown"}`}
      actions={
        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={launchReview}
            disabled={busy}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
          >
            <Scale className="w-3.5 h-3.5" /> Run AI Review
          </button>
          <button
            onClick={launchObligations}
            disabled={busy}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <CalendarClock className="w-3.5 h-3.5" /> Extract Obligations
          </button>
          <button
            onClick={draftEmail}
            disabled={busy}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <Mail className="w-3.5 h-3.5" /> Draft Email
          </button>
          <Link
            href={`/negotiation?contract=${c.id}`}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <Sparkles className="w-3.5 h-3.5" /> Negotiate
          </Link>
        </div>
      }
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      {/* Metadata strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-6">
        <div className="bg-white border border-slate-200 rounded-lg p-3.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">Status</p>
          <div className="mt-1"><StatusBadge status={c.status} /></div>
        </div>
        <div className="bg-white border border-slate-200 rounded-lg p-3.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">Risk Level</p>
          <div className="mt-1"><SeverityBadge level={c.risk_level || "unknown"} /></div>
        </div>
        <div className="bg-white border border-slate-200 rounded-lg p-3.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">Effective</p>
          <p className="text-xs font-semibold text-slate-800 mt-1">{c.effective_date || "Not stated"}</p>
        </div>
        <div className="bg-white border border-slate-200 rounded-lg p-3.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">Expiry / Renewal</p>
          <p className="text-xs font-semibold text-slate-800 mt-1">{c.expiry_date || c.renewal_date || "Not stated"}</p>
        </div>
        <div className="bg-white border border-slate-200 rounded-lg p-3.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">Source Document</p>
          {docHref ? (
            <a
              href={docHref}
              target="_blank"
              rel="noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:underline"
            >
              Open file <ExternalLink className="w-3 h-3" />
            </a>
          ) : (
            <p className="text-xs text-slate-500 mt-1">Stored privately</p>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="border-b border-slate-200 flex gap-1 px-4 pt-2">
          {[
            { id: "clauses", label: `Clauses (${data.clauses.length})` },
            { id: "findings", label: `Risk Findings (${data.findings.length})` },
            { id: "qa", label: "Hybrid RAG Q&A" },
            { id: "investigate", label: "Investigation Agent" },
            { id: "versions", label: `Versions (${data.versions.length})` },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id as typeof tab)}
              className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-colors ${
                tab === t.id
                  ? "border-indigo-600 text-indigo-700"
                  : "border-transparent text-slate-500 hover:text-slate-900"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="p-5">
          {tab === "clauses" && (
            <div className="space-y-3">
              {data.clauses.map((cl) => (
                <div key={cl.id} className="border border-slate-200 rounded-lg p-4">
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <h3 className="text-sm font-semibold text-slate-900">{cl.section_title || cl.clause_type}</h3>
                    <div className="flex items-center gap-2 text-[11px]">
                      <span className="px-2 py-0.5 bg-slate-100 rounded text-slate-600 capitalize">
                        {cl.clause_type.replace(/_/g, " ")}
                      </span>
                      <span className="px-2 py-0.5 bg-indigo-50 text-indigo-700 rounded font-medium">
                        Page {cl.page_number}
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">{cl.clause_text}</p>
                </div>
              ))}
            </div>
          )}

          {tab === "findings" && (
            <div className="space-y-3">
              {data.findings.length === 0 ? (
                <p className="text-xs text-slate-500 py-8 text-center">
                  No findings yet. Click &ldquo;Run AI Review&rdquo; to execute the LangGraph review workflow.
                </p>
              ) : (
                data.findings.map((f) => (
                  <div key={f.id} className="border border-slate-200 rounded-lg p-4">
                    <div className="flex items-center justify-between gap-2 mb-2 flex-wrap">
                      <div className="flex items-center gap-2">
                        <SeverityBadge level={f.severity} />
                        <span className="text-sm font-semibold text-slate-900 capitalize">
                          {f.category.replace(/_/g, " ")}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        {f.page_number && (
                          <span className="text-[11px] bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded font-medium">
                            Page {f.page_number}
                          </span>
                        )}
                        <StatusBadge status={f.verification_status} />
                      </div>
                    </div>
                    <p className="text-xs text-slate-700 mb-2">{f.description}</p>
                    {f.evidence_text && (
                      <blockquote className="text-[11px] bg-slate-50 border-l-2 border-indigo-400 px-3 py-2 text-slate-600 italic mb-2">
                        &ldquo;{f.evidence_text}&rdquo;
                      </blockquote>
                    )}
                    <p className="text-xs text-emerald-700">
                      <strong>Suggested action:</strong> {f.suggested_action}
                    </p>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === "qa" && (
            <div className="space-y-4">
              <form onSubmit={handleAsk} className="flex gap-2">
                <input
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Ask about payment terms, termination notice, liability caps..."
                  className="flex-1 px-3.5 py-2.5 text-sm border border-slate-300 rounded-lg outline-none focus:border-indigo-500"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" /> Ask
                </button>
              </form>
              {answer && (
                <div className="border border-slate-200 rounded-lg p-4 bg-slate-50">
                  <p className="text-xs text-slate-500 mb-2">
                    Source: {answer.provider || "hybrid-retrieval"}
                  </p>
                  <RichAnswer text={answer.answer} />
                  {answer.sources?.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {answer.sources.map((s, i) => (
                        <span key={i} className="text-[11px] bg-white border border-slate-200 px-2.5 py-1 rounded-full text-slate-600">
                          {s.section_title} · Page {s.page_number} · Score {s.score}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {tab === "investigate" && (
            <div className="space-y-4">
              <div className="text-xs text-slate-600 bg-indigo-50/70 border border-indigo-200/80 rounded-lg px-3.5 py-2.5">
                <strong>Read-Only Tool-Calling Agent:</strong> Chooses its own safe tools (metadata, hybrid search, page lookup, playbook, deadline calculator, quote verifier) up to 3 turns. Strictly rate-limited to protect free-tier AI quotas.
              </div>
              <form onSubmit={handleInvestigate} className="flex gap-2">
                <input
                  value={invQuestion}
                  onChange={(e) => setInvQuestion(e.target.value)}
                  placeholder='e.g. "If we terminate before expiry, what notice deadline applies and does it meet company policy?"'
                  className="flex-1 px-3.5 py-2.5 text-sm border border-slate-300 rounded-lg outline-none focus:border-indigo-500"
                />
                <button
                  type="submit"
                  disabled={busy || !invQuestion.trim()}
                  className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
                >
                  <Sparkles className="w-3.5 h-3.5" /> {busy ? "Investigating..." : "Investigate"}
                </button>
              </form>
              {invResult && (
                <div className="space-y-4">
                  <div className="border border-slate-200 rounded-lg p-4 bg-slate-50">
                    <div className="flex items-center justify-between gap-2 flex-wrap text-[11px] text-slate-500 mb-2">
                      <span>
                        Provider: <strong>{invResult.provider}</strong> · Tool turns: <strong>{invResult.turns_used}</strong>
                      </span>
                      {invResult.rate_limit && (
                        <span>
                          Rate limit remaining: <strong>{invResult.rate_limit.remaining}/{invResult.rate_limit.limit_per_minute}</strong> per min
                        </span>
                      )}
                    </div>
                    <RichAnswer text={invResult.answer} />
                    {invResult.verified_citations.length > 0 && (
                      <div className="mt-3 pt-3 border-t border-slate-200 space-y-1.5">
                        <p className="text-[11px] font-semibold text-slate-600 uppercase tracking-wider">Quote Verification</p>
                        {invResult.verified_citations.map((vc, i) => (
                          <div key={i} className="text-xs flex items-center gap-2">
                            <StatusBadge status={vc.verified ? "verified" : "downgraded"} />
                            <span className="text-slate-700 italic">&ldquo;{vc.quote}&rdquo;</span>
                            {vc.actual_page && <span className="text-[11px] text-indigo-700">(Page {vc.actual_page})</span>}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {invResult.tool_trace.length > 0 && (
                    <div className="border border-slate-200 rounded-lg overflow-hidden">
                      <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                        Dynamic Tool Execution Trace ({invResult.tool_trace.length} calls)
                      </div>
                      <div className="divide-y divide-slate-100">
                        {invResult.tool_trace.map((step, i) => (
                          <div key={i} className="px-4 py-3 text-xs">
                            <div className="flex items-center justify-between gap-2 mb-1">
                              <div className="flex items-center gap-2">
                                <span className="px-1.5 py-0.5 bg-indigo-50 text-indigo-700 rounded text-[10px] font-semibold">
                                  Turn {step.turn}
                                </span>
                                <code className="font-semibold text-slate-900">{step.tool_name}</code>
                              </div>
                              <StatusBadge status={step.status} />
                            </div>
                            <p className="text-[11px] text-slate-500 font-mono">
                              args: {JSON.stringify(step.args)}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {tab === "versions" && (
            <div className="space-y-2">
              {data.versions.map((v) => (
                <div key={v.id} className="border border-slate-200 rounded-lg px-4 py-3 flex items-center justify-between text-xs">
                  <div>
                    <span className="font-semibold text-slate-900">Version {v.version_number}</span>
                    <span className="text-slate-500 ml-2">{v.filename}</span>
                  </div>
                  <span className="text-slate-400">
                    {v.uploaded_at ? new Date(v.uploaded_at).toLocaleString() : ""}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
