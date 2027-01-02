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
      className={`relative overflow-hidden rounded-card border border-white/80 bg-white/85 shadow-md backdrop-blur-xl transition-colors duration-200 hover:-translate-y-1 hover:shadow-xl hover:shadow-indigo-500/10 active:scale-[0.985] ${
        onClick ? "cursor-pointer" : ""
      } ${className}`}
    >
      <div className={`h-1 w-full ${accent}`} />
      {children}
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
        className="w-full max-w-lg overflow-hidden rounded-card border border-indigo-100 bg-white shadow-float animate-[camtrackEnter_0.2s_cubic-bezier(0.16,1,0.3,1)_both]"
      >
        <div className="flex items-center gap-3 border-b border-slate-100 px-4 py-3">
          <span className="text-indigo-700 text-sm">🔍</span>
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to workspace (Retail, Recording tools, Pain Points, Efficiency...)"
            className="w-full text-sm font-medium text-slate-800 placeholder:text-slate-400 focus:outline-none"
          />
          <kbd className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-bold text-slate-600">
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
              className="flex w-full items-center justify-between rounded-control px-3 py-2.5 text-left text-xs font-bold text-slate-700 transition hover:bg-indigo-50 hover:text-indigo-700"
            >
              <span>✨ {item.label}</span>
              <span className="text-slate-600">→</span>
            </button>
          ))}
          {filtered.length === 0 && (
            <p className="py-6 text-center text-xs text-slate-600">No matching workspaces</p>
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
      className="inline-flex items-center gap-2 rounded-control border border-indigo-200/80 bg-white/90 px-3 py-1.5 text-xs font-bold text-slate-600 shadow-sm transition hover:border-indigo-300 hover:text-indigo-700 active:scale-95"
      title="Quick Jump (Ctrl+K)"
    >
      <span className="text-indigo-700">⌘</span>
      <span className="hidden sm:inline">Quick Jump</span>
      <kbd className="rounded bg-slate-100 px-1.5 py-0.5 text-xs font-bold text-slate-600">
        Ctrl+K
      </kbd>
    </button>
  );
}
