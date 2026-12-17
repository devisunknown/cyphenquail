/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--canvas) / <alpha-value>)",
        "canvas-warm": "rgb(var(--canvas-warm) / <alpha-value>)",
        rail: "rgb(var(--rail) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        elevated: "rgb(var(--elevated) / <alpha-value>)",
        subtle: "rgb(var(--subtle) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        "line-strong": "rgb(var(--line-strong) / <alpha-value>)",
        ink: {
          DEFAULT: "rgb(var(--ink) / <alpha-value>)",
          soft: "rgb(var(--ink-soft) / <alpha-value>)",
          muted: "rgb(var(--ink-muted) / <alpha-value>)",
          faint: "rgb(var(--ink-faint) / <alpha-value>)",
        },
        solid: "rgb(var(--solid) / <alpha-value>)",
        "solid-ink": "rgb(var(--solid-ink) / <alpha-value>)",
        peach: {
          DEFAULT: "rgb(var(--peach) / <alpha-value>)",
          soft: "rgb(var(--peach-soft) / <alpha-value>)",
          deep: "rgb(var(--peach-deep) / <alpha-value>)",
        },
        good: "rgb(var(--good) / <alpha-value>)",
        bad: "rgb(var(--bad) / <alpha-value>)",
        warn: "rgb(var(--warn) / <alpha-value>)",
      },
      fontFamily: {
        sans: [
          "Urbanist",
          "ui-rounded",
          "SF Pro Rounded",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "sans-serif",
        ],
        display: [
          "ui-serif",
          "Iowan Old Style",
          "Palatino Linotype",
          "Palatino",
          "Georgia",
          "Cambria",
          "Times New Roman",
          "serif",
        ],
      },
      borderRadius: {
        card: "16px",
        panel: "20px",
        tile: "14px",
        pill: "999px",
      },
      boxShadow: {
        glass: "none",
        soft: "var(--shadow-card)",
        lift: "var(--shadow-card)",
        dark: "none",
        glow: "none",
        input: "none",
        bubble: "none",
        pop: "var(--shadow-pop)",
        card: "var(--shadow-card)",
      },
      keyframes: {
        "fade-in": {
          "0%": { opacity: "0", transform: "translateY(6px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "fade-in-fast": {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        caret: {
          "0%, 45%": { opacity: "1" },
          "55%, 100%": { opacity: "0" },
        },
        "soft-pulse": {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.55", transform: "scale(0.92)" },
        },
      },
      animation: {
        "fade-in": "fade-in 220ms ease-out both",
        "fade-in-fast": "fade-in-fast 160ms ease-out both",
        caret: "caret 1s steps(1, end) infinite",
        "soft-pulse": "soft-pulse 2.4s ease-in-out infinite",
      },
      transitionTimingFunction: {
        smooth: "cubic-bezier(0.22, 0.9, 0.24, 1)",
      },
    },
  },
  plugins: [],
};
