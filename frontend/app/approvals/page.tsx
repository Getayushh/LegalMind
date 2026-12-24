"use client";

import { useEffect, useState } from "react";
import { Check, CheckSquare, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { ApprovalRequest } from "@/lib/types";

export default function ApprovalsPage() {
  const [items, setItems] = useState<ApprovalRequest[]>([]);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ type: "error" | "success"; text: string } | null>(null);

  async function load() {
    setLoading(true);
    try {
      const res = await apiFetch<{ items: ApprovalRequest[] }>("/api/v1/approvals/");
      setItems(res.items || []);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load approvals." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function decide(id: string, decision: "approve" | "reject") {
    setBusyId(id);
    setNotice(null);
    try {
      await apiFetch(`/api/v1/approvals/${id}/${decision}`, {
        method: "POST",
        body: JSON.stringify({ comment: comments[id] || "" }),
      });
      setNotice({
        type: "success",
        text: `Request ${decision === "approve" ? "approved" : "rejected"} and LangGraph workflow resumed.`,
      });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Action failed." });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <AppShell
      title="Approval Centre"
      subtitle="Human-in-the-loop governance: decisions resume paused LangGraph workflows from checkpoint"
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      {loading ? (
        <LoadingRows />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<CheckSquare className="w-5 h-5" />}
          title="No approval requests"
          description="When an agent reaches a consequential step (finalizing a review, negotiation, or obligation schedule), it pauses here for sign-off."
        />
      ) : (
        <div className="space-y-4">
          {items.map((a) => (
            <div key={a.id} className="bg-white border border-slate-200 rounded-xl p-5">
              <div className="flex items-center justify-between gap-2 mb-3 flex-wrap">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 capitalize">
                    {a.action_type.replace(/_/g, " ")}
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    Workflow: {a.workflow_id.slice(0, 12)}… · Requested {a.created_at ? new Date(a.created_at).toLocaleString() : ""}
                  </p>
                </div>
                <StatusBadge status={a.approval_status} />
              </div>

              <pre className="text-[11px] bg-slate-50 border border-slate-200 rounded-lg p-3 text-slate-700 overflow-x-auto mb-3">
                {JSON.stringify(a.payload_json, null, 2)}
              </pre>

              {a.approval_status === "pending" ? (
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    value={comments[a.id] || ""}
                    onChange={(e) => setComments((prev) => ({ ...prev, [a.id]: e.target.value }))}
                    placeholder="Optional reviewer comment..."
                    className="flex-1 px-3 py-2 text-xs border border-slate-300 rounded-lg"
                  />
                  <button
                    onClick={() => decide(a.id, "approve")}
                    disabled={busyId === a.id}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2 text-xs font-semibold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <Check className="w-3.5 h-3.5" /> Approve &amp; Resume
                  </button>
                  <button
                    onClick={() => decide(a.id, "reject")}
                    disabled={busyId === a.id}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2 text-xs font-semibold bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-50"
                  >
                    <X className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>
              ) : (
                <p className="text-xs text-slate-500">
                  Reviewed {a.reviewed_at ? new Date(a.reviewed_at).toLocaleString() : ""}
                  {a.reviewer_comment ? ` — "${a.reviewer_comment}"` : ""}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
