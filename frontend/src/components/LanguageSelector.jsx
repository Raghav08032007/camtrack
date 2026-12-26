import React, { useEffect, useRef, useState } from "react";

const LANGUAGES = [
  { code: "en", name: "English", native: "English", tag: "EN" },
  { code: "ta", name: "Tamil", native: "தமிழ் (Tamil)", tag: "TA" },
  { code: "hi", name: "Hindi", native: "हिन्दी (Hindi)", tag: "HI" },
];

export default function LanguageSelector({ value = "en", onChange }) {
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);
  const active = LANGUAGES.find((l) => l.code === value) || LANGUAGES[0];

  useEffect(() => {
    function handleOutside(e) {
      if (boxRef.current && !boxRef.current.contains(e.target)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  return (
    <div ref={boxRef} className="relative inline-block text-left">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-2 rounded-control border border-indigo-200 bg-white/95 px-3.5 py-2 text-xs font-bold text-slate-800 shadow-sm hover:border-indigo-400"
      >
        <span className="rounded-md bg-indigo-600 px-1.5 py-0.5 text-xs font-bold text-white">
          {active.tag}
        </span>
        <span>{active.native}</span>
        <svg
          className={`h-3.5 w-3.5 text-indigo-600 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
          viewBox="0 0 20 20"
          fill="currentColor"
        >
          <path
            fillRule="evenodd"
            d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
            clipRule="evenodd"
          />
        </svg>
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-52 overflow-hidden rounded-card border border-indigo-200/80 bg-white/95 p-1.5 shadow-float backdrop-blur-xl">
          <div className="px-2.5 py-1.5 text-xs font-bold text-indigo-700">
            Select Summary Language
          </div>
          {LANGUAGES.map((lang) => {
            const selected = lang.code === active.code;
            return (
              <button
                key={lang.code}
                type="button"
                onClick={() => {
                  onChange(lang.code);
                  setOpen(false);
                }}
                className={`mt-0.5 flex w-full items-center justify-between rounded-control px-3 py-2 text-left text-xs font-bold transition-colors active:scale-95 ${
                  selected
                    ? "bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 text-white shadow-md"
                    : "text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
                }`}
              >
                <span>{lang.native}</span>
                <span
                  className={`rounded-md px-1.5 py-0.5 text-xs font-bold ${
                    selected ? "bg-white/20 text-white" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {lang.tag}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
