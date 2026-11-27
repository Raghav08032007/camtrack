import React from "react";

const TONE_STYLES = {
  indigo: "from-indigo-600/10 via-violet-600/10 to-cyan-500/10 border-indigo-200/70 text-indigo-800",
  amber: "from-amber-500/12 via-orange-500/10 to-rose-500/10 border-amber-200/80 text-amber-900",
  cyan: "from-cyan-500/12 via-sky-500/10 to-indigo-500/10 border-cyan-200/80 text-cyan-900",
  violet: "from-violet-500/12 via-fuchsia-500/10 to-teal-500/10 border-violet-200/80 text-violet-900",
};

export default function MarqueeTicker({ items = [], tone = "indigo" }) {
  const cls = TONE_STYLES[tone] || TONE_STYLES.indigo;
  const doubled = [...items, ...items];

  return (
    <div className={`marquee-wrapper rounded-2xl border bg-gradient-to-r px-3 py-2.5 shadow-sm ${cls}`}>
      <div className="marquee-track items-center gap-6">
        {doubled.map((item, idx) => (
          <span key={idx} className="inline-flex items-center gap-2 whitespace-nowrap text-xs font-bold tracking-wide">
            <span className="h-2 w-2 rounded-full bg-current opacity-70" />
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}
