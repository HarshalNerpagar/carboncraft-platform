import type {Metadata} from "next";
import PrivacyPage from "@/components/market-pages/PrivacyPage";
export const metadata: Metadata = {
  title: "Privacy Policy",
  description:
    "What we collect, at which step, and what we never ask for. We never take your PIN, OTP or bank login. Card images are purged after crafting.",
};
export default function Page(){return <PrivacyPage/>;}
