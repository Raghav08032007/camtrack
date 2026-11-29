import React from "react";

const TONE_STYLES = {
  indigo:
    "from-indigo-600 via-violet-600 to-cyan-500 border-indigo-400/50 text-white shadow-md shadow-indigo-500/20",
  amber:
    "from-amber-500 via-orange-500 to-rose-500 border-amber-400/50 text-white shadow-md shadow-amber-500/20",
  cyan:
    "from-cyan-500 via-sky-500 to-indigo-600 border-cyan-400/50 text-white shadow-md shadow-cyan-500/20",
  violet:
    "from-violet-600 via-fuchsia-600 to-pink-500 border-fuchsia-400/50 text-white shadow-md shadow-fuchsia-500/20",
  emerald:
    "from-emerald-500 via-teal-500 to-cyan-500 border-emerald-400/50 text-white shadow-md shadow-emerald-500/20",
};

export default function MarqueeTicker({ items = [], tone = "indigo" }) {
  const cls = TONE_STYLES[tone] || TONE_STYLES.indigo;
  const doubled = [...items, ...items];

  return (
    <div className={`marquee-wrapper gradient-animate rounded-2xl border bg-gradient-to-r px-3.5 py-2.5 ${cls}`}>
      <div className="marquee-track items-center gap-7">
        {doubled.map((item, idx) => (
          <span key={idx} className="inline-flex items-center gap-2 whitespace-nowrap text-xs font-extrabold tracking-wide">
            <span className="h-2 w-2 animate-pulse rounded-full bg-white/90" />
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}
