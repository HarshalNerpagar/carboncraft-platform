// app/error.tsx — route-segment error boundary (client component, required by Next). Wraps
// the app below the root layout, so the global header/footer still frame this. Calm,
// apologetic copy in the site voice, a "Try again" that calls reset() to re-render the
// failed segment, and the single WhatsApp escape hatch via constants. English only.
"use client";

import { useEffect } from "react";
import { Button, WhatsAppIcon } from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";

export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Surface for logging/monitoring; never blocks the fallback UI.
    console.error(error);
  }, [error]);

  return (
    <main className="flex flex-1 flex-col items-center justify-center bg-paper px-5 py-20 text-center">
      <p className="eyebrow text-text-muted">Something went wrong</p>
      <h1 className="display display-h1 mt-4 text-ink">Our side hiccuped.</h1>
      <p className="mt-4 max-w-[46ch] text-lg text-text-muted">
        This one is on us, not on you. Nothing about your card or your money changed. Try
        again, and if it keeps happening, message us and we will sort it fast.
      </p>

      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Button variant="primary" onClick={() => reset()}>
          Try again
        </Button>
        <Button variant="secondary" href="/">
          Back home
        </Button>
      </div>

      <WhatsAppLink
        context="Hi! I hit an error on carboncraft.in and need help."
        className="mt-8 inline-flex items-center gap-2 text-sm font-semibold text-ink underline underline-offset-2 hover:decoration-2"
      >
        <WhatsAppIcon size={18} />
        Message us on WhatsApp
      </WhatsAppLink>
    </main>
  );
}
