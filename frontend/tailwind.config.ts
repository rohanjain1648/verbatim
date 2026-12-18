import type { Config } from "tailwindcss";

// Palette after staysthir.com: charcoal ink, ivory paper, sand lines, sage for "supports",
// terracotta for "contradicts" / "needs your eye". Components use Tailwind's stone, emerald and
// amber scales, so those three scales are remapped here and every screen follows.
const ink = {
  50: "#FBF9F5", // paper
  100: "#F3EEE4",
  200: "#E8E0D3",
  300: "#D9CDBD", // sand: hairlines and borders
  400: "#B3AEA6",
  500: "#85817A",
  600: "#66625C",
  700: "#4A4844",
  800: "#33312E",
  900: "#1F1F1F", // charcoal ink
  950: "#141414",
};

const sage = {
  50: "#F0F3EF",
  100: "#DFE7DF",
  200: "#C4D1C5",
  300: "#A2B4A4",
  400: "#859A87",
  500: "#6B7F6E",
  600: "#5A6E5D",
  700: "#4E6352",
  800: "#3E5042",
  900: "#2F3D33",
  950: "#1E2821",
};

const terracotta = {
  50: "#FAF1EB",
  100: "#F4E1D4",
  200: "#EAC7B2",
  300: "#DCA587",
  400: "#CE8D69",
  500: "#C47F5A",
  600: "#A9683F",
  700: "#8F5534",
  800: "#76452B",
  900: "#5E3723",
  950: "#3E2416",
};

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        stone: ink,
        emerald: sage,
        amber: terracotta,
        ivory: "#F7F3EB",
        paper: "#FBF9F5",
        ink: "#1F1F1F",
        muted: "#4A4844",
        border: "#D9CDBD",
        accent: "#C47F5A",
        ochre: "#A9843F",
      },
      fontFamily: {
        sans: ["var(--font-text)", "Inter", "Arial", "sans-serif"],
        // Headings across the app use `font-serif`; it is the display grotesk.
        serif: ["var(--font-display)", "var(--font-text)", "Arial", "sans-serif"],
        // Customers' exact words, and only those, are set in a book serif.
        quote: ["var(--font-quote)", "Georgia", "serif"],
      },
      borderRadius: {
        DEFAULT: "9px",
        card: "14px",
      },
      boxShadow: {
        soft: "0 1px 0 rgba(31,31,31,.04), 0 6px 24px rgba(31,31,31,.07)",
        lift: "0 1px 0 rgba(31,31,31,.04), 0 10px 32px rgba(31,31,31,.12)",
      },
      transitionTimingFunction: {
        calm: "cubic-bezier(.22,1,.36,1)",
      },
    },
  },
  plugins: [],
};

export default config;
