/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        base: "#0a1020", panel: "#121826", raised: "#1a2233", line: "#263249",
        ink: "#e6ebf5", mute: "#8b98b3", accent: { DEFAULT: "#2fc4b2", dim: "#1b6f66" }, azure: "#5b8def",
        ok: "#3fb98a", bad: "#ef6b6b", warn: "#e3b341",
      },
      fontFamily: { sans: ["Manrope", "ui-sans-serif", "system-ui", "sans-serif"], mono: ["JetBrains Mono", "ui-monospace", "monospace"] },
    },
  },
  plugins: [],
};
