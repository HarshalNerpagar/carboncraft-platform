// components/legal/PolicyLayout.tsx — honest-rewrite policy pages (plan/06 v2).
// Plain-language summary up top, a jump nav, then sections. Grep-gate holds: every number
// in policy copy is passed in already-formatted from lib/constants — this file invents none.
import type { ReactNode } from "react";
import { SectionEyebrow, DottedDivider } from "@/components/ui";
import { PageShell } from "./PageShell";

export interface PolicySection {
  id: string;
  title: string;
  body: ReactNode;
}

export interface PolicyLayoutProps {
  title: string;
  /** One-line plain-language framing under the H1. */
  intro: string;
  /** Plain-language summary bullets shown up top (plan/06 "summary up top"). */
  summary?: string[];
  /** OWNER-VERIFY effective date. */
  lastUpdated?: string;
  sections: PolicySection[];
}

export function PolicyLayout({
  title,
  intro,
  summary,
  lastUpdated = "17 July 2026",
  sections,
}: PolicyLayoutProps) {
  return (
    <PageShell waContext={`Hi! A question about the ${title.toLowerCase()}`}>
      <article className="mx-auto w-full max-w-[760px] px-5 py-12">
        <SectionEyebrow>POLICY</SectionEyebrow>
        <h1 className="display display-h2 mt-4 text-ink">{title}</h1>
        <p className="mt-3 text-lg text-text-muted">{intro}</p>
        <p className="mt-1 text-xs text-text-muted">Last updated: {lastUpdated}</p>

        {summary && summary.length > 0 && (
          <div className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
            <p className="eyebrow mb-3">In plain language</p>
            <ul className="space-y-2 text-[0.95rem] text-ink">
              {summary.map((s, i) => (
                <li key={i} className="flex gap-2">
                  <span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-verify" />
                  <span>{s}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Jump nav */}
        <nav className="mt-8 flex flex-wrap gap-x-4 gap-y-2 text-sm" aria-label="On this page">
          {sections.map((s) => (
            <a key={s.id} href={`#${s.id}`} className="link">
              {s.title}
            </a>
          ))}
        </nav>

        <DottedDivider className="my-8" />

        <div className="space-y-10">
          {sections.map((s) => (
            <section key={s.id} id={s.id} className="scroll-mt-24">
              <h2 className="text-xl font-bold text-ink">{s.title}</h2>
              <div className="mt-3 space-y-3 text-[0.95rem] leading-relaxed text-text-muted [&_a]:text-ink [&_a]:underline [&_a]:underline-offset-2 [&_strong]:text-ink">
                {s.body}
              </div>
            </section>
          ))}
        </div>
      </article>
    </PageShell>
  );
}
