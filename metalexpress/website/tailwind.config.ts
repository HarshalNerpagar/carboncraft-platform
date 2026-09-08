import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        // PORCELAIN + INK palette (cool, restrained, editorial luxe)
        porcelain: "#F5F6F7", // page background
        paper: "#FFFFFF", // surfaces / cards
        mist: "#ECEEF1", // subtle panels
        fog: "#F0F1F3", // alt panel
        ink: "#0B0B0C", // primary text
        graphite: "#43464C", // secondary text
        slate: "#73777E", // muted / hint text
        line: "#E4E6E9", // hairline borders
        "line-strong": "#D2D5DA",
        recommend: "#157347", // success / recommended green
        "recommend-soft": "#E8F3EC",
        // soft metallic champagne for the faintest premium accents
        champagne: "#B79768",
        "champagne-soft": "#F2EBDF",
      },
      fontFamily: {
        display: ["var(--font-display)", "ui-serif", "Georgia", "serif"],
        body: ["var(--font-body)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      letterSpacing: {
        tightest: "-0.045em",
        tighter2: "-0.025em",
        widestplus: "0.26em",
      },
      maxWidth: {
        shell: "1200px",
      },
      boxShadow: {
        card: "0 1px 2px rgba(11,11,12,0.04), 0 10px 30px -16px rgba(11,11,12,0.14)",
        "card-hover":
          "0 2px 4px rgba(11,11,12,0.05), 0 28px 56px -20px rgba(11,11,12,0.22)",
        float: "0 36px 70px -28px rgba(11,11,12,0.32)",
        cardlift: "0 50px 90px -40px rgba(11,11,12,0.55)",
        ring: "0 0 0 1px #E4E6E9",
        inset: "inset 0 1px 0 rgba(255,255,255,0.6)",
      },
      keyframes: {
        sheen: {
          "0%": { transform: "translateX(-130%) skewX(-12deg)", opacity: "0" },
          "40%": { opacity: "0.9" },
          "100%": { transform: "translateX(240%) skewX(-12deg)", opacity: "0" },
        },
        floaty: {
          "0%, 100%": { transform: "translateY(0) rotate(0deg)" },
          "50%": { transform: "translateY(-8px) rotate(-0.4deg)" },
        },
        marquee: {
          "0%": { transform: "translateX(0)" },
          "100%": { transform: "translateX(-50%)" },
        },
        fadeUp: {
          "0%": { opacity: "0", transform: "translateY(14px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        sheen: "sheen 6s ease-in-out infinite",
        floaty: "floaty 7s ease-in-out infinite",
        marquee: "marquee 30s linear infinite",
        "fade-up": "fadeUp 0.7s cubic-bezier(0.22,1,0.36,1) both",
      },
    },
  },
  plugins: [],
};

export default config;
