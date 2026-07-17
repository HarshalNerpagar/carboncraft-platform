// lib/seo/jsonld.ts — serialize JSON-LD the way the Next 16 guide requires: escape "<"
// so data-driven strings can never close the <script> element (XSS hardening). Use this
// for every application/ld+json emit site instead of raw JSON.stringify.
export function jsonLdString(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
