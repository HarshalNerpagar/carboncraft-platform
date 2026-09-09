import { sendFirstPaidPixelOnce } from "./first-paid";

type PixelWindow = Window & { fbq?: (...args: unknown[]) => void };
type PixelEvent = { method: "track" | "trackCustom"; name: string; params: Record<string, unknown>; eventId?: string };
const pending: PixelEvent[] = [];
const MAX_PENDING = 100;
let listening = false;

/** An in-memory fallback for bootstrap races. Meta's own early stub handles an
 * SDK that is still downloading. Neither queue proves server receipt. */
export function flushMetaEvents(): void {
  if (typeof window === "undefined") return;
  const pixel = (window as PixelWindow).fbq;
  if (!pixel) return;
  while (pending.length) {
    const event = pending[0];
    try {
      if (event.eventId) {
        let storage: Storage | undefined;
        try { storage = window.localStorage; } catch { /* memory fallback */ }
        sendFirstPaidPixelOnce(event.eventId, () => pixel(event.method, event.name, event.params, { eventID: event.eventId }), storage);
      } else pixel(event.method, event.name, event.params);
      pending.shift();
    } catch { return; } // Retry on the next event/readiness notification.
  }
}

export function sendMetaEvent(method: PixelEvent["method"], name: string, params: Record<string, unknown>, eventId?: string): void {
  if (typeof window === "undefined") return;
  if (!listening) {
    window.addEventListener?.("cc:meta-ready", flushMetaEvents);
    listening = true;
  }
  if (eventId && pending.some(event => event.eventId === eventId)) {
    flushMetaEvents();
    return;
  }
  if (pending.length >= MAX_PENDING) {
    const disposable = pending.findIndex(event => !event.eventId);
    pending.splice(disposable < 0 ? 0 : disposable, 1);
  }
  pending.push({ method, name, params: { ...params }, eventId });
  flushMetaEvents();
}

/** Public path context only; never add order tokens or URL query data to params. */
export function pixelPageContext(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const path = window.location.pathname
    .replace(/^\/(checkout\/details|card-details|track)\/[^/]+/, "/$1/[order]");
  return { page_path: path, page_location: `${window.location.origin ?? ""}${path}` };
}
