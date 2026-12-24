"use client";

import { useEffect, useState } from "react";
import { BookOpen, Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { Playbook } from "@/lib/types";

export default function PlaybooksPage() {
  const [playbooks, setPlaybooks] = useState<Playbook[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const [pbTitle, setPbTitle] = useState("");
  const [pbType, setPbType] = useState("all");

  const [rulePbId, setRulePbId] = useState("");
  const [ruleName, setRuleName] = useState("");
  const [ruleCondition, setRuleCondition] = useState("");
  const [ruleClauseType, setRuleClauseType] = useState("payment_terms");
  const [ruleSeverity, setRuleSeverity] = useState("high");
  const [ruleWording, setRuleWording] = useState("");

  async function load() {
    setLoading(true);
    try {
      const res = await apiFetch<{ items: Playbook[] }>("/api/v1/playbooks/");
      setPlaybooks(res.items || []);
      if (!rulePbId && res.items?.length) setRulePbId(res.items[0].id);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load playbooks." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function createPlaybook(e: React.FormEvent) {
    e.preventDefault();
    if (!pbTitle.trim()) return;
    try {
      await apiFetch("/api/v1/playbooks/", {
        method: "POST",
        body: JSON.stringify({ title: pbTitle, contract_type: pbType, status: "approved" }),
      });
      setPbTitle("");
      setNotice({ type: "success", text: "Company playbook created." });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not create playbook." });
    }
  }

  async function createRule(e: React.FormEvent) {
    e.preventDefault();
    if (!rulePbId || !ruleName.trim() || !ruleCondition.trim()) return;
    try {
      await apiFetch("/api/v1/policies/", {
        method: "POST",
        body: JSON.stringify({
          playbook_id: rulePbId,
          rule_name: ruleName,
          rule_description: ruleCondition,
          expected_condition: ruleCondition,
          clause_type: ruleClauseType,
          severity: ruleSeverity,
          preferred_wording: ruleWording || null,
          status: "approved",
        }),
      });
      setRuleName("");
      setRuleCondition("");
      setRuleWording("");
      setNotice({ type: "success", text: "Policy rule added to playbook." });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not add policy rule." });
    }
  }

  return (
    <AppShell
      title="Company Playbook & Organizational Memory"
      subtitle="Organization-scoped approved rules (kept strictly separate from AI-generated drafts)"
    >
      {notice && (
        <div className="mb-4">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-5 mb-6">
        <form onSubmit={createPlaybook} className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900">Create Playbook</h2>
          <input
            value={pbTitle}
            onChange={(e) => setPbTitle(e.target.value)}
            placeholder="e.g. Standard Vendor Agreement Playbook"
            required
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
          />
          <select value={pbType} onChange={(e) => setPbType(e.target.value)} className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white">
            <option value="all">All Contract Types</option>
            <option value="vendor_agreement">Vendor Agreement</option>
            <option value="saas_agreement">SaaS Agreement</option>
            <option value="service_agreement">Service Agreement</option>
            <option value="nda">NDA</option>
          </select>
          <button className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700">
            <Plus className="w-3.5 h-3.5" /> Create Playbook
          </button>
        </form>

        <form onSubmit={createRule} className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900">Add Policy Rule</h2>
          <div className="grid grid-cols-2 gap-2">
            <select value={rulePbId} onChange={(e) => setRulePbId(e.target.value)} className="px-3 py-2 text-xs border border-slate-300 rounded-lg bg-white">
              {playbooks.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
            </select>
            <select value={ruleClauseType} onChange={(e) => setRuleClauseType(e.target.value)} className="px-3 py-2 text-xs border border-slate-300 rounded-lg bg-white">
              <option value="payment_terms">Payment Terms</option>
              <option value="limitation_of_liability">Limitation of Liability</option>
              <option value="indemnification">Indemnification</option>
              <option value="termination">Termination</option>
              <option value="renewal">Renewal</option>
              <option value="confidentiality">Confidentiality</option>
              <option value="data_protection">Data Protection</option>
            </select>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              value={ruleName}
              onChange={(e) => setRuleName(e.target.value)}
              placeholder="Rule name"
              required
              className="col-span-2 px-3 py-2 text-xs border border-slate-300 rounded-lg"
            />
            <select value={ruleSeverity} onChange={(e) => setRuleSeverity(e.target.value)} className="px-3 py-2 text-xs border border-slate-300 rounded-lg bg-white">
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <input
            value={ruleCondition}
            onChange={(e) => setRuleCondition(e.target.value)}
            placeholder="Expected condition (e.g. Standard payment terms must be Net 30)"
            required
            className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg"
          />
          <textarea
            value={ruleWording}
            onChange={(e) => setRuleWording(e.target.value)}
            placeholder="Preferred fallback wording (optional)"
            rows={2}
            className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg"
          />
          <button
            disabled={!rulePbId}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-slate-900 text-white rounded-lg hover:bg-slate-800 disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" /> Add Rule
          </button>
        </form>
      </div>

      {loading ? (
        <LoadingRows />
      ) : playbooks.length === 0 ? (
        <EmptyState
          icon={<BookOpen className="w-5 h-5" />}
          title="No playbooks configured"
          description="Create your first company playbook to guide autonomous contract reviews and negotiation drafts."
        />
      ) : (
        <div className="space-y-4">
          {playbooks.map((pb) => (
            <div key={pb.id} className="bg-white border border-slate-200 rounded-xl overflow-hidden">
              <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">{pb.title}</h3>
                  <p className="text-[11px] text-slate-500">
                    Scope: {pb.contract_type.replace(/_/g, " ")} · Version {pb.version}
                  </p>
                </div>
                <StatusBadge status={pb.status} />
              </div>
              <div className="divide-y divide-slate-100">
                {pb.rules.length === 0 ? (
                  <p className="px-5 py-4 text-xs text-slate-500">No rules yet.</p>
                ) : (
                  pb.rules.map((r) => (
                    <div key={r.id} className="px-5 py-3.5 text-xs">
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <div className="flex items-center gap-2">
                          <SeverityBadge level={r.severity} />
                          <span className="font-semibold text-slate-900">{r.rule_name}</span>
                        </div>
                        <StatusBadge status={r.status} />
                      </div>
                      <p className="text-slate-600">{r.expected_condition}</p>
                      {r.preferred_wording && (
                        <p className="text-emerald-700 mt-1 italic">Preferred wording: &ldquo;{r.preferred_wording}&rdquo;</p>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
