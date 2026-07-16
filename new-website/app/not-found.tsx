// app/not-found.tsx — branded 404 (server component). Renders inside the root layout, so
// the global header/footer stay in place; this only fills the content slot. Also the catch
// -all for any unmatched URL (Next 16: root app/not-found handles global 404s). Paper
// ground, display heading in the site idiom, three real exits plus the single WhatsApp
// entry via constants. English only, no em dashes.
import { Button, ArrowRightIcon, WhatsAppIcon } from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";

export default function NotFound() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center bg-paper px-5 py-20 text-center">
      <p className="eyebrow text-text-muted">Error 404</p>
      <h1 className="display display-h1 mt-4 text-ink">This page does not exist.</h1>
      <p className="mt-4 max-w-[46ch] text-lg text-text-muted">
        The link may be old or mistyped. Your card and your money are safe. Let us point you
        back to something real.
      </p>

      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Button variant="primary" href="/designs">
          Browse designs
          <ArrowRightIcon size={18} />
        </Button>
        <Button variant="secondary" href="/how-it-works">
          How it works
        </Button>
        <Button variant="quiet" href="/">
          Back home
        </Button>
      </div>

      <WhatsAppLink
        context="Hi! I hit a broken link on carboncraft.in and need help finding something."
        className="mt-8 inline-flex items-center gap-2 text-sm font-semibold text-ink underline underline-offset-2 hover:decoration-2"
      >
        <WhatsAppIcon size={18} />
        Ask us on WhatsApp
      </WhatsAppLink>
    </main>
  );
}
