"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { loadUaeSession, type UaeCheckoutSession } from "./checkout-session";
import { formatAED } from "@/lib/market";
export function UaeReceipt({ order }: { order: string }) {
  const [receipt, setReceipt] = useState<UaeCheckoutSession | null>(null);
  useEffect(() => {
    const s = loadUaeSession(order);
    setReceipt(s?.orderToken ? s : null);
  }, [order]);
  return (
    <main className="mx-auto w-full max-w-2xl px-5 py-16">
      <p className="text-sm text-text-muted">CarbonCraft UAE</p>
      <h1 className="display mt-3 text-4xl">
        {receipt ? "Thank you for your order." : "Your order confirmation"}
      </h1>
      {receipt ? (
        <>
          <p className="mt-6">
            {receipt.designName} · {formatAED(receipt.amount)}
          </p>
          <p className="mt-3 text-text-muted">
            Advance received. {formatAED((receipt.total ?? 349) - receipt.amount)} remains payable before dispatch. Keep your
            payment receipt; our team will confirm the order details with you.
          </p>
          {!receipt.detailsComplete && (
            <Link
              href={`/ae/checkout/details/${encodeURIComponent(order)}`}
              className="mt-5 inline-block underline"
            >
              Complete your delivery details
            </Link>
          )}
        </>
      ) : (
        <p className="mt-6 text-text-muted">
          We cannot verify an order from this page alone. Please refer to your
          payment receipt or contact the CarbonCraft team if you have paid. Do
          not make a second payment while confirmation is pending.
        </p>
      )}
      <Link className="mt-8 inline-block underline" href="/ae/designs">
        Back to the UAE collection
      </Link>
    </main>
  );
}
