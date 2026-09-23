import type { Metadata } from "next";
import { Header } from "@/components/layout/Header";
import { Footer } from "@/components/layout/Footer";
import { AnnouncementBar } from "@/components/layout/AnnouncementBar";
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
  return <UaeChrome header={<><AnnouncementBar market="AE"/><Header market="AE"/></>} footer={<Footer market="AE"/>}>{children}</UaeChrome>;
}
