"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BookOpen,
  CalendarClock,
  CheckSquare,
  FileDiff,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Scale,
  Settings,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/contracts", label: "Contracts", icon: FileText },
  { href: "/reviews", label: "Contract Review", icon: Scale },
  { href: "/negotiation", label: "Negotiation", icon: Sparkles },
  { href: "/comparison", label: "Comparison", icon: FileDiff },
  { href: "/obligations", label: "Obligations", icon: CalendarClock },
  { href: "/playbooks", label: "Company Playbook", icon: BookOpen },
  { href: "/agent-activity", label: "Agent Activity", icon: Activity },
  { href: "/approvals", label: "Approval Centre", icon: CheckSquare },
  { href: "/audit", label: "Audit History", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  async function handleLogout() {
    await logout();
    document.cookie = "session=; max-age=0; path=/";
    router.push("/");
  }

  const initials = (user?.email || "U").slice(0, 2).toUpperCase();

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="px-5 py-5 border-b border-slate-200 flex items-center justify-between">
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-slate-900 text-white flex items-center justify-center">
            <Scale className="w-4 h-4" />
          </div>
          <div>
            <p className="text-sm font-bold text-slate-900 leading-none">
              LegalMind <span className="text-indigo-600">2.0</span>
            </p>
            <p className="text-[10px] text-slate-500 mt-1">Autonomous Legal Ops</p>
          </div>
        </Link>
        <button
          className="lg:hidden text-slate-500 hover:text-slate-800"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-0.5">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || (href !== "/dashboard" && pathname.startsWith(href));
          return (
            <Link
              key={href}
              href={href}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                active
                  ? "bg-indigo-50 text-indigo-700"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <Icon className={`w-4 h-4 ${active ? "text-indigo-600" : "text-slate-400"}`} />
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-slate-200 p-3">
        <div className="flex items-center gap-2.5 px-2 py-2 rounded-lg bg-slate-50">
          <div className="w-7 h-7 rounded-full bg-indigo-600 text-white flex items-center justify-center text-xs font-bold shrink-0">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-medium text-slate-800 truncate">{user?.email || "Account"}</p>
            <p className="text-[10px] text-slate-500">Workspace Member</p>
          </div>
        </div>
        <button
          onClick={handleLogout}
          className="mt-2 w-full flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs text-slate-500 hover:text-red-600 hover:bg-red-50 transition-colors"
        >
          <LogOut className="w-3.5 h-3.5" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-60 bg-white border-r border-slate-200 fixed inset-y-0 left-0 z-30">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setMobileOpen(false)} />
          <aside className="relative w-64 max-w-[80vw] bg-white h-full shadow-xl z-10">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 lg:pl-60 flex flex-col min-w-0">
        {/* Privacy Notice Strip (Required for free-tier Gemini deployment) */}
        <div className="bg-amber-50 border-b border-amber-200/80 px-4 lg:px-8 py-2 flex items-center gap-2 text-[11px] text-amber-900">
          <ShieldAlert className="w-3.5 h-3.5 shrink-0 text-amber-600" />
          <span>
            <strong>Demo &amp; Free-Tier Notice:</strong> Do not upload confidential, privileged, or PII-bearing real contracts. Free-tier AI APIs may retain content for product improvement. Automated outputs are not legal advice.
          </span>
        </div>

        {/* Top Header */}
        <header className="bg-white border-b border-slate-200 px-4 lg:px-8 py-4 flex items-center justify-between gap-4 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden text-slate-600 hover:text-slate-900"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="min-w-0">
              <h1 className="text-lg font-bold text-slate-900 truncate">{title}</h1>
              {subtitle && <p className="text-xs text-slate-500 truncate mt-0.5">{subtitle}</p>}
            </div>
          </div>
          {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
        </header>

        <main className="flex-1 px-4 lg:px-8 py-6 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
