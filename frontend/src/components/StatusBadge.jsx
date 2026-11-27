import React from "react";

const STYLES = {
  OK: "bg-emerald-50 text-emerald-700 border-emerald-200 shadow-sm shadow-emerald-100",
  DEGRADED: "bg-amber-50 text-amber-700 border-amber-200 shadow-sm shadow-amber-100",
  OFFLINE: "bg-rose-50 text-rose-700 border-rose-200 shadow-sm shadow-rose-100",
};

export default function StatusBadge({ status }) {
  const cls = STYLES[status] || STYLES.OFFLINE;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold tracking-wide ${cls}`}
    >
      <span className="relative flex h-2 w-2">
        {status === "OK" && (
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
        )}
        <span className="relative inline-flex h-2 w-2 rounded-full bg-current" />
      </span>
      {status || "OFFLINE"}
    </span>
  );
}
