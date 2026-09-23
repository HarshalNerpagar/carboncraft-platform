import Link from "next/link";
import { HeroShowcase } from "@/components/home/HeroShowcase";
import {
  homepageHeroDesigns,
  homepageFeaturedDesigns,
} from "@/components/home/featured-designs";
import { formatAED, UAE_PRICE } from "@/lib/market";
export default function Page() {
  return (
    <main>
      <section className="mx-auto grid max-w-[1200px] items-center gap-8 px-5 py-10 md:grid-cols-2 md:py-16">
        <div className="order-2 md:order-1">
          <p className="mb-4 text-xs uppercase tracking-[.2em] text-text-muted">
            The UAE collection
          </p>
          <h1 className="display display-h1">
            Your card.
            <br />
            Made personal.
          </h1>
          <p className="mt-5 max-w-md text-lg text-text-muted">
            Choose a metal design that feels like you. Transfer your existing
            chip at home—your bank card stays in your hands.
          </p>
          <p className="display mt-6 text-4xl">{formatAED(UAE_PRICE)}</p>
          <p className="mt-2 text-sm text-text-muted">
            Card, self-transfer kit, shipping and import charges included.
            <br />
            UAE checkout is being prepared. Pay AED 49 to book and AED 300
            before dispatch when ordering opens.
          </p>
          <Link
            className="mt-7 inline-block rounded-full bg-ink px-7 py-4 font-semibold text-paper"
            href="/ae/designs"
          >
            Explore the collection →
          </Link>
        </div>
        <div className="order-1 md:order-2">
          <HeroShowcase
            slides={homepageHeroDesigns.map((d) => ({
              ...d,
              href: `/ae${d.href}`,
            }))}
          />
        </div>
      </section>
      <section
        id="how-it-works"
        className="border-y border-steel-light bg-surface px-5 py-12"
      >
        <div className="mx-auto max-w-[1200px]">
          <h2 className="display text-3xl">Your bank card never leaves you.</h2>
          <div className="mt-8 grid gap-8 md:grid-cols-3">
            {[
              [
                "01",
                "Choose your design",
                "Browse the same CarbonCraft collection, crafted in our Indian workshop.",
              ],
              [
                "02",
                "Receive your kit",
                "Your selected metal card and self-transfer kit travel to your UAE address.",
              ],
              [
                "03",
                "Transfer your chip",
                "Follow the instructions at home. Check compatibility before ordering.",
              ],
            ].map(([n, h, t]) => (
              <div key={n}>
                <p className="text-sm text-text-muted">{n}</p>
                <h3 className="mt-2 text-lg font-semibold">{h}</h3>
                <p className="mt-2 text-text-muted">{t}</p>
              </div>
            ))}
          </div>
          <div className="mt-8 rounded-xl border border-steel-light p-5">
            <strong>A clear trade-off</strong>
            <p className="mt-2 text-text-muted">
              Classic does not retain physical tap-to-pay. Full service and
              TapNpay are available only to customers in India. We will confirm
              your card’s compatibility before engraving.
            </p>
          </div>
        </div>
      </section>
      <section className="mx-auto max-w-[1200px] px-5 py-12">
        <div className="mb-7 flex items-center justify-between gap-4">
          <h2 className="display text-3xl">Find your design.</h2>
          <Link className="underline" href="/ae/designs">
            All designs →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
          {homepageFeaturedDesigns.map((d) => (
            <Link key={d.href} href={`/ae${d.href}`}>
              <img
                src={d.thumb}
                alt={d.alt}
                width="600"
                height="780"
                className="w-full rounded-xl bg-surface"
              />
              <p className="mt-2 text-sm font-semibold">{d.name}</p>
            </Link>
          ))}
        </div>
      </section>
    </main>
  );
}
