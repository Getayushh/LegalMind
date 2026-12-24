"use client";

import { useEffect, useState } from "react";
import { History } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { AuditLog } from "@/lib/types";

export default function AuditPage() {
  const [items, setItems] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<{ items: AuditLog[] }>("/api/v1/audit/?limit=100")
      .then((res) => setItems(res.items || []))
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load audit trail."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <AppShell
      title="Audit History"
      subtitle="Organization-scoped record of uploads, workflow runs, policy edits, and human approvals"
    >
      {error && (
        <div className="mb-4">
          <AlertBanner type="error" message={error} onClose={() => setError("")} />
        </div>
      )}

      {loading ? (
        <LoadingRows />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<History className="w-5 h-5" />}
          title="No audit events yet"
          description="Actions performed in your workspace are automatically recorded here."
        />
      ) : (
        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="px-5 py-3">Timestamp</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Resource</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-5 py-3">Metadata</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((l) => (
                <tr key={l.id}>
                  <td className="px-5 py-3 text-slate-500 whitespace-nowrap">
                    {l.created_at ? new Date(l.created_at).toLocaleString() : ""}
                  </td>
                  <td className="px-4 py-3 font-semibold text-slate-900">{l.action}</td>
                  <td className="px-4 py-3 text-slate-600">
                    {l.resource_type} {l.resource_id ? `(${l.resource_id.slice(0, 8)}…)` : ""}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{l.user_id}</td>
                  <td className="px-5 py-3 text-slate-500 font-mono text-[11px]">
                    {JSON.stringify(l.metadata_json)}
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
