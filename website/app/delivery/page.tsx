import type { Metadata } from "next";
import ShippingFormClient from "../shipping/ShippingFormClient";

export const metadata: Metadata = {
  title: "Delivery Details | CarbonCraft",
  description:
    "Enter your delivery address to receive your premium metal card.",
  robots: "noindex, nofollow",
};

export default function DeliveryPage() {
  return <ShippingFormClient mode="delivery" />;
}
