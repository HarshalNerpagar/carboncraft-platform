import type { Metadata } from "next";
import { UaeChrome } from "@/components/uae/UaeChrome";
export const metadata: Metadata = {
  title: {
    default: "Metal cards for the UAE · CarbonCraft",
    template: "%s · CarbonCraft UAE",
  },
  description:
    "Explore personalised metal cards and self-transfer kits for the United Arab Emirates.",
  robots: { index: false, follow: false },
  openGraph: { siteName: "CarbonCraft", locale: "en_AE", type: "website" },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return <UaeChrome>{children}</UaeChrome>;
}
