/** @type {import('tailwindcss').Config} */
import colors from "tailwindcss/colors";
// Phase 5 design tokens (docs/plan-v2/PHASE5_DESIGN.md). Colours are CSS variables in src/index.css so every
// screen uses one palette; text colours are all at least 4.5:1 on white.
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        // Older screens used indigo/violet/fuchsia/purple as decoration; they now all mean the one brand blue.
        indigo: colors.blue,
        violet: colors.blue,
        fuchsia: colors.blue,
        purple: colors.blue,
        canvas: v("canvas"),
        surface: v("surface"),
        line: v("line"),
        ink: { DEFAULT: v("ink"), soft: v("ink-soft"), muted: v("ink-muted") },
        brand: { DEFAULT: v("brand"), strong: v("brand-strong"), soft: v("brand-soft") },
        ok: { DEFAULT: v("ok"), soft: v("ok-soft") },
        warn: { DEFAULT: v("warn"), soft: v("warn-soft") },
        danger: { DEFAULT: v("danger"), soft: v("danger-soft") },
        labs: { DEFAULT: v("labs"), soft: v("labs-soft") },
      },
      fontFamily: {
        sans: [
          '"Noto Sans Variable"',
          '"Noto Sans Tamil Variable"',
          '"Noto Sans Devanagari Variable"',
          "system-ui",
          "sans-serif",
        ],
      },
      borderRadius: { control: "8px", card: "12px" },
      boxShadow: { float: "0 8px 24px -8px rgb(15 23 42 / 0.18), 0 2px 6px -2px rgb(15 23 42 / 0.08)" },
      minHeight: { touch: "44px" },
      minWidth: { touch: "44px" },
    },
  },
  plugins: [],
};
