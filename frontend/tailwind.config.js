/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ice: "#F7FBFF",
        ink: "#06163B",
        muted: "#516079",
        line: "#DFE8F3",
        accent: "#1B17FF",
        "accent-2": "#5C58FF",
        "accent-soft": "#0867F2",
        navy: "#092B68",
        violet: "#844DFF",
        ok: "#12C978",
        danger: "#FF5B73",
        warn: "#B7791F",
      },
      fontFamily: {
        sans: ["Inter", "Manrope", "system-ui", "sans-serif"],
        display: ["Space Grotesk", "Inter", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      boxShadow: {
        cta: "0 14px 34px rgba(27, 23, 255, 0.28)",
        card: "0 18px 48px rgba(8, 103, 242, 0.08)",
      },
      borderRadius: {
        card: "18px",
      },
    },
  },
  plugins: [],
};
