import type { Metadata } from "next";
import HowItWorksPage from "@/components/market-pages/HowItWorksPage";
export const metadata: Metadata = {
  title: "How it works",
  description:
    "Every step from choosing a design to moving your chip in minutes, plus which card chips can become metal cards and how we keep your card, data and money safe.",
  alternates: { canonical: "/how-it-works" },
};
export default function Page() { return <HowItWorksPage />; }
