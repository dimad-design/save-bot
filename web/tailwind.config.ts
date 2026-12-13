import type { Config } from "tailwindcss";

/*
 * Design-system aliases point at the CSS variables in src/app/globals.css
 * (Save Library design system, Cosmos-based). They hold full colours, so
 * Tailwind opacity modifiers (bg-ink/50) do not apply to them.
 * The DS "surface" token is exposed as `panel` (kept after the old
 * `surface.*` palette was removed, so class names stay stable).
 */
const v = (name: string) => `var(--${name})`;

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        bg: { DEFAULT: v("bg"), subtle: v("bg-subtle") },
        panel: v("surface"),
        fill: { DEFAULT: v("fill"), strong: v("fill-strong") },
        line: { DEFAULT: v("line"), strong: v("line-strong"), control: v("line-control") },
        ink: {
          DEFAULT: v("ink"),
          secondary: v("ink-secondary"),
          muted: v("ink-muted"),
          disabled: v("ink-disabled"),
        },
        primary: { DEFAULT: v("primary"), hover: v("primary-hover"), on: v("on-primary") },
        danger: { DEFAULT: v("danger"), soft: v("danger-soft") },
        signal: v("signal"),
        success: v("success"),
        media: { overlay: v("media-overlay"), on: v("on-media") },
        glass: v("glass"),
        scrim: v("scrim"),
        focus: v("focus"),
      },
      fontFamily: {
        sans: [v("font-sans")],
      },
      fontSize: {
        display: ["34px", { lineHeight: "38px", letterSpacing: "-0.025em", fontWeight: "600" }],
        title: ["24px", { lineHeight: "30px", letterSpacing: "-0.02em", fontWeight: "600" }],
        headline: ["17px", { lineHeight: "22px", letterSpacing: "-0.01em", fontWeight: "600" }],
        body: ["15px", { lineHeight: "22px" }],
        label: ["14px", { lineHeight: "20px", fontWeight: "500" }],
        caption: ["13px", { lineHeight: "18px" }],
        micro: ["11px", { lineHeight: "14px", letterSpacing: "0.01em", fontWeight: "600" }],
      },
      borderRadius: {
        "ds-xs": v("radius-xs"),
        "ds-sm": v("radius-sm"),
        "ds-md": v("radius-md"),
        "ds-lg": v("radius-lg"),
        "ds-xl": v("radius-xl"),
        "ds-2xl": v("radius-2xl"),
        pill: v("radius-full"),
      },
      boxShadow: {
        card: v("shadow-card"),
        float: v("shadow-float"),
        pop: v("shadow-pop"),
      },
      height: {
        "control-sm": v("control-sm"),
        "control-md": v("control-md"),
        "control-lg": v("control-lg"),
      },
      backdropBlur: {
        glass: v("glass-blur"),
      },
      transitionTimingFunction: {
        ds: "cubic-bezier(.2,.8,.2,1)",
      },
      maxWidth: {
        page: "1280px",
      },
    },
  },
  plugins: [],
};

export default config;
