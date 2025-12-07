import type { Metadata } from "next";
import { notFound } from "next/navigation";
import TokenOrderClient from "./TokenOrderClient";

const API_BASE_URL = process.env.API_BASE_URL || "";
const LARAVEL_API_KEY = process.env.LARAVEL_API_KEY || process.env.WEBSITE_API_KEY || "";

interface TokenOrderPageProps {
  params: Promise<{ token: string }>;
}

// Fetch token data server-side
async function getTokenOrder(token: string) {
  try {
    const res = await fetch(`${API_BASE_URL}/pre-order-tokens/${token}`, {
      headers: {
        "X-API-Key": LARAVEL_API_KEY,
        Accept: "application/json",
      },
      cache: "no-store", // Always fresh data
    });

    if (!res.ok) {
      return null;
    }

    const data = await res.json();

    if (!data.success) {
      return null;
    }

    return data.token;
  } catch (error) {
    console.error("Token fetch error:", error);
    return null;
  }
}

export async function generateMetadata({
  params,
}: TokenOrderPageProps): Promise<Metadata> {
  const { token } = await params;

  return {
    title: "Complete Your Order | CarbonCraft",
    description:
      "Complete your premium metal card order. Fill in customization details and confirm your order.",
    robots: "noindex, nofollow", // Don't index token pages
    alternates: {
      canonical: `/order/${token}`,
    },
  };
}

export default async function TokenOrderPage({ params }: TokenOrderPageProps) {
  const { token } = await params;
  const tokenData = await getTokenOrder(token);

  if (!tokenData) {
    notFound();
  }

  return <TokenOrderClient tokenData={tokenData} token={token} />;
}
