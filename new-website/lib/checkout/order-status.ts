// lib/checkout/order-status.ts — maps the shared backend's order status strings to
// our OrderStatus enum (lib/types) and builds the /track timeline. The backend enum
// (legacy/backend/app/models/order.py OrderStatus) is richer/different from ours, so
// we normalise here — one place, so the timeline can't drift.

import type { Method, OrderStatus } from "@/lib/types";
import { DELIVERY } from "@/lib/constants";

/** Backend → our OrderStatus. Unknown values fall back to "reserved". */
export function mapBackendStatus(raw: string | null | undefined): OrderStatus {
  switch ((raw ?? "").toLowerCase()) {
    case "pending":
    case "confirmed":
    case "advance_received":
      return "reserved";
    case "design_pending":
      return "details_pending";
    case "design_approved":
      return "details_completed";
    case "in_production":
    case "quality_check":
      return "crafting";
    case "ready_to_ship":
      return "ready_to_dispatch";
    case "shipped":
      return "dispatched";
    case "delivered":
      return "delivered";
    case "cancelled":
      return "cancelled";
    case "refunded":
      return "refunded";
    default:
      return "reserved";
  }
}

export type TrackStep = {
  key: OrderStatus;
  label: string;
  detail: string;
};

/**
 * The visible timeline (plan/06 /track). Method-aware: self-transfer dispatches a
 * KIT, full-service dispatches the finished card. Ordered from first to last.
 */
export function trackSteps(method: Method): TrackStep[] {
  const dispatchLabel = method === "self" ? "Kit on the way" : "Card dispatched";
  const dispatchDetail =
    method === "self"
      ? `Your self-transfer kit ships in ${DELIVERY.self}.`
      : `Your finished card ships in ${DELIVERY.full}.`;
  return [
    { key: "reserved", label: "Reserved", detail: "Deposit received. Your slot is locked." },
    { key: "details_completed", label: "Details in", detail: "Name-to-engrave & address confirmed." },
    { key: "crafting", label: "Crafting", detail: "Being made in our Nashik workshop." },
    { key: "dispatched", label: dispatchLabel, detail: dispatchDetail },
    { key: "delivered", label: "Delivered", detail: "In your hands." },
  ];
}

/** Rank of a status on the linear timeline (details_pending sits with reserved). */
export function statusRank(status: OrderStatus): number {
  const order: OrderStatus[] = [
    "reserved",
    "details_pending",
    "details_completed",
    "crafting",
    "ready_to_dispatch",
    "balance_due",
    "dispatched",
    "in_transit",
    "delivered",
  ];
  const i = order.indexOf(status);
  return i === -1 ? 0 : i;
}

/** Which timeline step index a status has reached (for the checkmark fill). */
export function reachedStepIndex(status: OrderStatus, steps: TrackStep[]): number {
  const rank = statusRank(status);
  let reached = 0;
  steps.forEach((s, i) => {
    if (statusRank(s.key) <= rank) reached = i;
  });
  return reached;
}

export const TERMINAL_STATUSES: ReadonlySet<OrderStatus> = new Set([
  "delivered",
  "refunded",
  "cancelled",
]);

/** Human label for a raw/normalised status (fallback display). */
export function statusLabel(status: OrderStatus): string {
  return status
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}
