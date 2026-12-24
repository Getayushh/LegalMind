"use client";

import { useEffect, useState } from "react";
import { Activity, CheckCircle2, PauseCircle, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { WorkflowEvent, WorkflowRun } from "@/lib/types";

export default function AgentActivityPage() {
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [selected, setSelected] = useState<WorkflowRun | null>(null);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadWorkflows() {
    setLoading(true);
    try {
      const res = await apiFetch<{ items: WorkflowRun[] }>("/api/v1/agent/workflows");
      const items = res.items || [];
      setWorkflows(items);
      if (items.length && !selected) {
        selectWorkflow(items[0]);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load workflows.");
    } finally {
      setLoading(false);
    }
  }

  async function selectWorkflow(wf: WorkflowRun) {
    setSelected(wf);
    try {
      const res = await apiFetch<{ events: WorkflowEvent[] }>(`/api/v1/agent/workflows/${wf.id}/events`);
      setEvents(res.events || []);
    } catch {
      setEvents([]);
    }
  }

  useEffect(() => {
    loadWorkflows();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <AppShell
      title="Agent Activity & Execution Trace"
      subtitle="Actual persisted LangGraph node executions, tool calls, interrupts, and recovery events"
    >
      {error && (
        <div className="mb-4">
          <AlertBanner type="error" message={error} onClose={() => setError("")} />
        </div>
      )}

      {loading ? (
        <LoadingRows />
      ) : workflows.length === 0 ? (
        <EmptyState
          icon={<Activity className="w-5 h-5" />}
          title="No agent workflows recorded"
          description="Trigger a contract review, negotiation, comparison, or obligation extraction to view real execution events here."
        />
      ) : (
        <div className="grid lg:grid-cols-3 gap-5">
          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-600">
              Workflow Runs ({workflows.length})
            </div>
            <div className="divide-y divide-slate-100 max-h-[600px] overflow-y-auto">
              {workflows.map((wf) => (
                <button
                  key={wf.id}
                  onClick={() => selectWorkflow(wf)}
                  className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${
                    selected?.id === wf.id ? "bg-indigo-50/70" : ""
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900 capitalize">
                      {wf.workflow_type.replace(/_/g, " ")}
                    </span>
                    <StatusBadge status={wf.status} />
                  </div>
                  <p className="text-[11px] text-slate-500 mt-1">
                    Current node: {wf.current_step || "start"}
                  </p>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5">
            {selected && (
              <>
                <div className="flex items-center justify-between gap-3 mb-5 pb-4 border-b border-slate-200">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900 capitalize">
                      {selected.workflow_type.replace(/_/g, " ")}
                    </h2>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      Thread: <code className="text-slate-700">{selected.thread_id}</code>
                    </p>
                  </div>
                  <StatusBadge status={selected.status} />
                </div>

                {selected.error_message && (
                  <div className="mb-4">
                    <AlertBanner type="warning" message={selected.error_message} />
                  </div>
                )}

                <ol className="relative border-l border-slate-200 ml-2 space-y-4">
                  {events.map((ev) => {
                    const icon =
                      ev.event_type === "workflow_failed" || ev.event_type === "tool_failed" ? (
                        <XCircle className="w-4 h-4 text-red-500" />
                      ) : ev.event_type === "approval_requested" ? (
                        <PauseCircle className="w-4 h-4 text-amber-500" />
                      ) : (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                      );
                    return (
                      <li key={ev.id} className="ml-5">
                        <span className="absolute -left-2 bg-white rounded-full">{icon}</span>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-semibold text-slate-900">{ev.node_name || ev.event_type}</span>
                          <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                            {ev.event_type}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {ev.created_at ? new Date(ev.created_at).toLocaleTimeString() : ""}
                          </span>
                        </div>
                        {Object.keys(ev.payload || {}).length > 0 && (
                          <pre className="mt-1 text-[11px] bg-slate-50 border border-slate-200 rounded p-2 text-slate-600 overflow-x-auto">
                            {JSON.stringify(ev.payload, null, 2)}
                          </pre>
                        )}
                      </li>
                    );
                  })}
                </ol>
              </>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
