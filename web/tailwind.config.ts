import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          DEFAULT: "#09090b",
          card: "#121216",
          elevated: "#1a1a20",
          border: "#27272f",
        },
      },
    },
  },
  plugins: [],
};

export default config;
