import type { Metadata } from "next";
import FaqPage from "@/components/market-pages/FaqPage";
export const metadata: Metadata = {
  title: "Metal card FAQ: safety, chip transfer, delivery",
  description:
    "Simple answers to the real questions: is my card safe, will tap work, what if I damage the chip, is it legal, what happens at expiry, and exactly what we see of your card.",
  alternates: { canonical: "/faq" },
};
export default function Page() { return <FaqPage />; }
