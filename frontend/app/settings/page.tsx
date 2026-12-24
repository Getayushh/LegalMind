"use client";

import { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, LoadingRows } from "@/components/Badges";
import { apiFetch } from "@/lib/api";

interface MeResponse {
  user_id: string;
  email: string;
  organization_id: string;
  organization_name: string;
  role: string;
  auth_mode: string;
  privacy_notice: { free_tier_warning: string; not_legal_advice: string; provider: string; fallback_enabled: boolean };
}

interface HealthResponse {
  app_env: string;
  database_dialect: string;
  storage_mode: string;
  checkpointer_mode: string;
  llm: { primary?: { provider: string; model: string; configured: boolean }; fallback_enabled: boolean };
  embedding: { provider: string; model: string; dimensions: number };
}

export default function SettingsPage() {
  const [me, setMe] = useState<MeResponse | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [usage, setUsage] = useState<{ total_requests: number; total_input_tokens: number; total_output_tokens: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      apiFetch<MeResponse>("/api/v1/auth/me"),
      apiFetch<HealthResponse>("/api/v1/admin/system-health"),
      apiFetch<{ total_requests: number; total_input_tokens: number; total_output_tokens: number }>("/api/v1/admin/usage"),
    ])
      .then(([m, h, u]) => {
        setMe(m);
        setHealth(h);
        setUsage(u);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load settings."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <AppShell title="Settings & System Health" subtitle="Workspace identity, model privacy controls, and free-tier diagnostics">
      {error && (
        <div className="mb-4">
          <AlertBanner type="error" message={error} onClose={() => setError("")} />
        </div>
      )}

      {loading ? (
        <LoadingRows />
      ) : (
        <div className="space-y-5 max-w-4xl">
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 flex gap-3">
            <ShieldAlert className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
            <div className="text-xs text-amber-900 space-y-1">
              <p className="font-bold">Privacy &amp; Legal Disclaimer</p>
              <p>{me?.privacy_notice.free_tier_warning}</p>
              <p>{me?.privacy_notice.not_legal_advice}</p>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <h2 className="text-sm font-bold text-slate-900 mb-3">Workspace Account</h2>
            <dl className="grid sm:grid-cols-2 gap-3 text-xs">
              <div><dt className="text-slate-500">Email</dt><dd className="font-medium text-slate-900">{me?.email}</dd></div>
              <div><dt className="text-slate-500">Organization</dt><dd className="font-medium text-slate-900">{me?.organization_name}</dd></div>
              <div><dt className="text-slate-500">Role</dt><dd className="font-medium text-slate-900 capitalize">{me?.role}</dd></div>
              <div><dt className="text-slate-500">Auth Provider</dt><dd className="font-medium text-slate-900">{me?.auth_mode}</dd></div>
            </dl>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <h2 className="text-sm font-bold text-slate-900 mb-3">System Health</h2>
            <dl className="grid sm:grid-cols-2 gap-3 text-xs">
              <div><dt className="text-slate-500">Environment</dt><dd className="font-medium text-slate-900">{health?.app_env}</dd></div>
              <div><dt className="text-slate-500">Database</dt><dd className="font-medium text-slate-900">{health?.database_dialect}</dd></div>
              <div><dt className="text-slate-500">Storage Mode</dt><dd className="font-medium text-slate-900">{health?.storage_mode}</dd></div>
              <div><dt className="text-slate-500">LangGraph Checkpointer</dt><dd className="font-medium text-slate-900">{health?.checkpointer_mode}</dd></div>
              <div><dt className="text-slate-500">Primary LLM</dt><dd className="font-medium text-slate-900">{health?.llm.primary?.provider} / {health?.llm.primary?.model} ({health?.llm.primary?.configured ? "configured" : "missing key"})</dd></div>
              <div><dt className="text-slate-500">Cross-Provider Fallback</dt><dd className="font-medium text-slate-900">{health?.llm.fallback_enabled ? "Enabled (opt-in)" : "Disabled (privacy safe)"}</dd></div>
              <div><dt className="text-slate-500">Embeddings</dt><dd className="font-medium text-slate-900">{health?.embedding.provider} / {health?.embedding.model} ({health?.embedding.dimensions}d)</dd></div>
              <div><dt className="text-slate-500">LLM Requests Logged</dt><dd className="font-medium text-slate-900">{usage?.total_requests ?? 0} ({usage?.total_input_tokens ?? 0} in / {usage?.total_output_tokens ?? 0} out tokens)</dd></div>
            </dl>
          </div>
        </div>
      )}
    </AppShell>
  );
}
