import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

/**
 * Framer-style Route Wrapper — smooth spring fade + upward glide
 */
export function MotionPage({ routeKey, children }) {
  return (
    <div
      key={routeKey}
      className="animate-[camtrackEnter_0.36s_cubic-bezier(0.16,1,0.3,1)_both]"
    >
      {children}
    </div>
  );
}

/**
 * Tactile Upright Bento Card (UI/UX Pro Max + Framer Motion physics)
 * - Crisp top accent bar
 * - Smooth hover elevation (-translate-y-1)
 * - Active click scale feedback (active:scale-[0.985])
 */
export function MotionCard({
  children,
  accent = "from-indigo-500 via-violet-500 to-fuchsia-500",
  className = "",
  onClick,
}) {
  return (
    <div
      onClick={onClick}
      className={`relative overflow-hidden rounded-2xl border border-white/80 bg-white/85 shadow-md shadow-indigo-500/5 backdrop-blur-xl transition-all duration-200 hover:-translate-y-1 hover:shadow-xl hover:shadow-indigo-500/10 active:scale-[0.985] ${
        onClick ? "cursor-pointer" : ""
      } ${className}`}
    >
      <div className={`h-1 w-full bg-gradient-to-r ${accent}`} />
      {children}
    </div>
  );
}

/**
 * Magic UI-style Live Telemetry Marquee Ticker
 */
export function LiveTickerBar({ items = [] }) {
  const defaultItems = [
    "Edge AI Online · YOLOX-S & Nano (Apache-2.0)",
    "ClearCam E2EE NVR Hub Active",
    "MySQL 8.0 Multi-Tenant Persistence",
    "5 Verticals · 140+ AI Modules Ready",
    "EN / தமிழ் / हिन्दी Multilingual Reports",
    "Owner Prompt Watch Loop Active (60s)",
  ];
  const list = items.length ? items : defaultItems;
  const doubled = [...list, ...list];

  return (
    <div className="relative overflow-hidden border-b border-indigo-100/70 bg-gradient-to-r from-indigo-950 via-slate-900 to-violet-950 py-1.5 text-[11px] font-semibold text-indigo-100">
      <div className="flex w-max animate-[camtrackMarquee_32s_linear_infinite] items-center gap-8 whitespace-nowrap px-4">
        {doubled.map((item, idx) => (
          <span key={idx} className="inline-flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
            <span>{item}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * Ctrl+K / Cmd+K Quick Workspace Command Palette (shadcn / Aceternity style)
 */
export function CommandPalette({ navItems = [], open, onClose }) {
  const [query, setQuery] = useState("");
  const nav = useNavigate();

  useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  if (!open) return null;

  const filtered = navItems.filter(
    (item) =>
      item.label.toLowerCase().includes(query.toLowerCase()) ||
      item.to.toLowerCase().includes(query.toLowerCase())
  );

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-start justify-center bg-slate-950/50 p-4 pt-20 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg overflow-hidden rounded-2xl border border-indigo-100 bg-white shadow-2xl animate-[camtrackEnter_0.2s_cubic-bezier(0.16,1,0.3,1)_both]"
      >
        <div className="flex items-center gap-3 border-b border-slate-100 px-4 py-3">
          <span className="text-indigo-500 text-sm">🔍</span>
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to workspace (Retail, ClearCam, Pain Points, Efficiency...)"
            className="w-full text-sm font-medium text-slate-800 placeholder:text-slate-400 focus:outline-none"
          />
          <kbd className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-500">
            ESC
          </kbd>
        </div>
        <div className="max-h-72 overflow-y-auto p-2">
          {filtered.map((item) => (
            <button
              key={item.to}
              onClick={() => {
                nav(item.to);
                onClose();
              }}
              className="flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left text-xs font-bold text-slate-700 transition hover:bg-indigo-50 hover:text-indigo-700"
            >
              <span>✨ {item.label}</span>
              <span className="text-slate-400">→</span>
            </button>
          ))}
          {filtered.length === 0 && (
            <p className="py-6 text-center text-xs text-slate-400">No matching workspaces</p>
          )}
        </div>
      </div>
    </div>
  );
}

export function CommandPaletteTrigger({ onClick }) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-2 rounded-xl border border-indigo-200/80 bg-white/90 px-3 py-1.5 text-xs font-bold text-slate-600 shadow-sm transition hover:border-indigo-300 hover:text-indigo-700 active:scale-95"
      title="Quick Jump (Ctrl+K)"
    >
      <span className="text-indigo-500">⌘</span>
      <span className="hidden sm:inline">Quick Jump</span>
      <kbd className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold text-slate-500">
        Ctrl+K
      </kbd>
    </button>
  );
}
