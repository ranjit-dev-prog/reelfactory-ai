import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        obsidian: "#070B14",
        panel: "#0D1322",
        panelBorder: "#1E293B",
        accent: "#38BDF8",
      },
    },
  },
  plugins: [],
};
export default config;
