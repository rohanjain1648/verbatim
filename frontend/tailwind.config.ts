import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        paper: "#faf8f5",
        ink: "#1c1917",
        muted: "#57534e",
        border: "#e7e2da",
        accent: "#7c2d12",
      },
    },
  },
  plugins: [],
};

export default config;
