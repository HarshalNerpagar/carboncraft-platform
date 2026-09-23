import type {Metadata} from "next";
import CustomPage from "@/components/market-pages/CustomPage";
export const metadata: Metadata = {
  title: "Design your own metal card",
  description:
    "Upload your own logo, art or photo, book for a small refundable deposit, and we send a preview on WhatsApp before we engrave anything. Your idea, your card, real metal.",
  alternates: { canonical: "/custom" },
};
export default function Page(){return <CustomPage/>;}
