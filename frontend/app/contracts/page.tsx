"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { FileText, Search, Trash2, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AlertBanner, EmptyState, LoadingRows, SeverityBadge, StatusBadge } from "@/components/Badges";
import { apiFetch } from "@/lib/api";
import type { Contract } from "@/lib/types";

export default function ContractsPage() {
  const fileRef = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<Contract[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState<{ type: "error" | "success" | "warning"; text: string } | null>(null);

  async function load(q = search) {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set("search", q.trim());
      const res = await apiFetch<{ items: Contract[] }>(`/api/v1/contracts/?${params.toString()}`);
      setItems(res.items || []);
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load contracts." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleUpload(file: File) {
    setUploading(true);
    setNotice(null);
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await apiFetch<{ contract: Contract; clause_count: number; warnings: string[] }>(
        "/api/v1/contracts/",
        { method: "POST", body: form }
      );
      const warnSuffix = res.warnings?.length ? ` Warnings: ${res.warnings.join(" ")}` : "";
      setNotice({
        type: res.warnings?.length ? "warning" : "success",
        text: `Uploaded "${res.contract.title}" (${res.clause_count} clauses, ${res.contract.page_count} page(s)).${warnSuffix}`,
      });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Upload failed." });
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleDelete(id: string, title: string) {
    if (!confirm(`Delete contract "${title}" and its associated findings?`)) return;
    try {
      await apiFetch(`/api/v1/contracts/${id}`, { method: "DELETE" });
      setNotice({ type: "success", text: `Deleted "${title}".` });
      await load();
    } catch (err: unknown) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Delete failed." });
    }
  }

  return (
    <AppShell
      title="Contracts Repository"
      subtitle="Upload PDF or DOCX contracts with page-preserving clause indexing"
      actions={
        <>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
          />
          <button
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
          >
            <Upload className="w-3.5 h-3.5" />
            {uploading ? "Uploading & Parsing..." : "Upload PDF / DOCX"}
          </button>
        </>
      }
    >
      {notice && (
        <div className="mb-5">
          <AlertBanner type={notice.type} message={notice.text} onClose={() => setNotice(null)} />
        </div>
      )}

      <div className="mb-4 flex items-center gap-2 max-w-md">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load(search)}
            placeholder="Search contracts by title..."
            className="w-full pl-9 pr-3 py-2 text-sm bg-white border border-slate-300 rounded-lg outline-none focus:border-indigo-500"
          />
        </div>
        <button
          onClick={() => load(search)}
          className="px-3 py-2 text-xs font-medium bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
        >
          Search
        </button>
      </div>

      {loading ? (
        <LoadingRows />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<FileText className="w-5 h-5" />}
          title="No contracts found"
          description="Upload a synthetic PDF or DOCX vendor agreement to start parsing, policy checks, and agentic review."
          action={
            <button
              onClick={() => fileRef.current?.click()}
              className="px-4 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
            >
              Upload first contract
            </button>
          }
        />
      ) : (
        <div className="bg-white border border-slate-200 rounded-xl overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="px-5 py-3 font-semibold">Contract</th>
                <th className="px-4 py-3 font-semibold">Type</th>
                <th className="px-4 py-3 font-semibold">Pages</th>
                <th className="px-4 py-3 font-semibold">Risk</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th className="px-4 py-3 font-semibold">Renewal</th>
                <th className="px-5 py-3 font-semibold text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {items.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70">
                  <td className="px-5 py-3.5">
                    <Link href={`/contracts/${c.id}`} className="font-semibold text-slate-900 hover:text-indigo-600">
                      {c.title}
                    </Link>
                    <p className="text-xs text-slate-500">
                      {c.counterparty || c.original_filename || "Unknown counterparty"}
                      {c.is_synthetic && " · Synthetic Demo"}
                    </p>
                  </td>
                  <td className="px-4 py-3.5 text-xs text-slate-600 capitalize">
                    {c.contract_type.replace(/_/g, " ")}
                  </td>
                  <td className="px-4 py-3.5 text-xs text-slate-600">{c.page_count}</td>
                  <td className="px-4 py-3.5">
                    <SeverityBadge level={c.risk_level || "unknown"} />
                  </td>
                  <td className="px-4 py-3.5">
                    <StatusBadge status={c.status} />
                  </td>
                  <td className="px-4 py-3.5 text-xs text-slate-600">{c.renewal_date || "—"}</td>
                  <td className="px-5 py-3.5 text-right whitespace-nowrap">
                    <Link
                      href={`/contracts/${c.id}`}
                      className="text-xs font-medium text-indigo-600 hover:underline mr-3"
                    >
                      Open
                    </Link>
                    <button
                      onClick={() => handleDelete(c.id, c.title)}
                      className="text-slate-400 hover:text-red-600 align-middle"
                      title="Delete contract"
                    >
                      <Trash2 className="w-4 h-4 inline" />
                    </button>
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
