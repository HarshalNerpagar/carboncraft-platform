import type { Metadata } from "next";
import OrderConfirmationClient from "./OrderConfirmationClient";

export const metadata: Metadata = {
  title: "Order Confirmed | CarbonCraft",
  description:
    "Your order has been confirmed. Thank you for choosing CarbonCraft premium metal cards.",
  robots: "noindex, nofollow",
};

export default function OrderConfirmationPage() {
  return <OrderConfirmationClient />;
}
