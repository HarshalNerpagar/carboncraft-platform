"use client";

import { useState } from "react";
import { ArrowRight } from "./Icons";
import Reveal from "./Reveal";

export default function Newsletter() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState(false);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.includes("@")) return;
    setDone(true);
  }

  return (
    <section id="about" className="border-t border-line bg-paper">
      <div className="mx-auto max-w-shell px-5 py-16 sm:px-8 sm:py-24">
        {/* About — short + punchy */}
        <Reveal>
          <p className="eyebrow mb-3">About</p>
          <p className="display max-w-3xl text-[clamp(1.6rem,6vw,2.6rem)] leading-[1.15] text-ink">
            We turn the card already in your wallet into a hand-finished metal
            one — <span className="text-slate">same number, same chip, same bank.</span>{" "}
            Sent in, transferred, returned — secure at every step.
          </p>
        </Reveal>

        {/* Newsletter */}
        <Reveal delay={0.1} className="mt-14 max-w-xl">
          <h2 className="text-xl font-semibold tracking-tight text-ink">
            Get launches & offers first
          </h2>
          <form onSubmit={submit} className="mt-5">
            <div className="flex items-center gap-3 border-b border-line-strong pb-3">
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email address"
                className="w-full bg-transparent text-lg text-ink placeholder:text-slate focus:outline-none"
              />
              <button
                type="submit"
                aria-label="Subscribe"
                className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-ink text-porcelain transition hover:bg-graphite"
              >
                <ArrowRight width={18} height={18} />
              </button>
            </div>
            {done && (
              <p className="mt-3 text-sm text-recommend">
                You&apos;re on the list — welcome to MetalExpress.
              </p>
            )}
          </form>
        </Reveal>
      </div>
    </section>
  );
}
