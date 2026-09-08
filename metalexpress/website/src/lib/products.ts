/**
 * Single source of truth for the MetalExpress product page.
 * Swapping in real imagery later = edit the `image` paths here only.
 * Until images exist, components fall back to the <CardVisual /> mock.
 */

export type CardDesign = {
  id: string;
  /** Short label used in the swatch row + selected-color readout */
  name: string;
  /** Brand line printed on the card mock */
  brandLabel: string;
  /** Price in paise (INR). 499900 = ₹4,999.00 */
  price: number;
  /** Optional compare-at (strikethrough) price in paise */
  compareAt?: number;
  /** Real image path; falls back to CardVisual when the file is absent */
  image: string;
  /** Visual styling for the placeholder CardVisual mock */
  variant: "black" | "platinum" | "green" | "obsidian" | "white" | "gold";
  /** Foil/engraving accent colour for the mock */
  accent: string;
};

export const PRODUCT = {
  brand: "MetalExpress",
  title: "Amex",
  tagline: "Your card, reborn in metal.",
  basePrice: 299900,
  baseCompareAt: 499900,
  currency: "INR",
  currencySymbol: "₹",
  ratingValue: 4.9,
  ratingCount: 2147,
} as const;

export const DESIGNS: CardDesign[] = [
  { id: "amex-platinum", name: "AMEX Platinum", brandLabel: "AMERICAN EXPRESS", price: 349900, compareAt: 499900, image: "/images/designs/amex-platinum.webp", variant: "platinum", accent: "#8A8F98" },
  { id: "amex-gold", name: "AMEX Gold", brandLabel: "AMERICAN EXPRESS", price: 349900, compareAt: 499900, image: "/images/designs/amex-gold.webp", variant: "gold", accent: "#B8902E" },
  { id: "black-centurion", name: "Black Centurion", brandLabel: "AMERICAN EXPRESS", price: 399900, compareAt: 599900, image: "/images/designs/amex-black.webp", variant: "black", accent: "#C9A24A" },
  { id: "amex-satellite", name: "AMEX Satellite", brandLabel: "AMERICAN EXPRESS", price: 399900, compareAt: 599900, image: "/images/designs/amex-space.webp", variant: "obsidian", accent: "#7C8AA0" },
  { id: "black-centurion-forest", name: "Black Centurion Forest", brandLabel: "AMERICAN EXPRESS", price: 399900, compareAt: 599900, image: "/images/designs/amex-flora.webp", variant: "green", accent: "#5C7A52" },
];

/** "Over 2,000 cards reborn in metal" — real customer / product photography. */
export const GALLERY: string[] = [
  "/images/social/01.webp",
  "/images/social/02.webp",
  "/images/social/03.webp",
  "/images/social/04.webp",
  "/images/social/05.webp",
  "/images/social/06.webp",
  "/images/social/07.webp",
];

export type TransferMethod = {
  id: "metalexpress" | "self";
  name: string;
  /** ultra-short label for the segmented control */
  short: string;
  blurb: string;
  /** delivery estimate shown in the buy-box trust strip */
  eta: string;
  recommended?: boolean;
  surcharge: number; // paise
};

export const TRANSFER_METHODS: TransferMethod[] = [
  {
    id: "self",
    name: "Self transfer",
    short: "DIY kit",
    blurb: "Kit + video guide · 2–4 days.",
    eta: "2–4 days",
    recommended: true,
    surcharge: -50000,
  },
  {
    id: "metalexpress",
    name: "Transfer by MetalExpress",
    short: "Done for you",
    blurb: "We do it for you · 5–8 days.",
    eta: "5–8 days",
    surcharge: 0,
  },
];

/** Quick-glance value props shown as chips near the buy box (replaces paragraphs). */
export type ValueProp = { icon: "card" | "shield" | "truck" | "clock"; label: string };
export const VALUE_PROPS: ValueProp[] = [
  { icon: "card", label: "Keep your number" },
  { icon: "shield", label: "100% chip success" },
  { icon: "truck", label: "Fully insured transit" },
  { icon: "clock", label: "Back in 24 hours" },
];

/**
 * Method-aware "How it works".
 * Two journeys the visitor can toggle between — self-transfer (recommended:
 * faster, cheaper, the card never leaves them) and done-for-you. Educates on
 * the transfer methods (chip transfer · steam · bimetal) by weaving them into
 * the relevant step rather than dumping jargon.
 *
 * Text + icon only (no imagery for now) — rendered as a connected timeline.
 */
export type ProcessStep = {
  /** Icon key — mapped to a line icon in Process.tsx (STEP_ICONS). */
  icon: "card" | "box" | "chip" | "check" | "send" | "truck";
  title: string;
  body: string;
  /** Short woven-in confidence / method line. */
  note?: string;
};

export type ProcessTrack = {
  id: "self" | "metalexpress";
  /** Toggle label. */
  tab: string;
  /** One-line promise shown under the toggle. */
  promise: string;
  /** Total turnaround chip. */
  duration: string;
  recommended?: boolean;
  steps: ProcessStep[];
};

export const PROCESS_TRACKS: ProcessTrack[] = [
  {
    id: "self",
    tab: "Self-transfer",
    promise: "Your card never leaves your hands.",
    duration: "2–4 days",
    recommended: true,
    steps: [
      {
        icon: "card",
        title: "Order online",
        body: "Choose your design and reserve it with a ₹1,000 advance. No card details needed — about two minutes.",
        note: "Secured by Razorpay",
      },
      {
        icon: "box",
        title: "Get your metal kit",
        body: "We craft your metal card and post it to you with a simple transfer kit and a step-by-step video guide.",
        note: "Crafted & shipped in 24 hours",
      },
      {
        icon: "chip",
        title: "Move your chip across",
        body: "Follow the 5-minute guide to lift your original chip into the metal body. Prefer to send only the chip? You can.",
        note: "Chip transfer — same number & bank",
      },
      {
        icon: "check",
        title: "Insert & pay",
        body: "Slot your metal card into any chip reader and pay as usual — same number, same account, and it never left your hands.",
        note: "Chip insert payments",
      },
    ],
  },
  {
    id: "metalexpress",
    tab: "We do it for you",
    promise: "Hands-off — our studio handles everything.",
    duration: "5–8 days",
    steps: [
      {
        icon: "card",
        title: "Order online",
        body: "Choose your design and reserve it with a ₹1,000 advance. We'll email you exactly what to do next.",
        note: "Secured by Razorpay",
      },
      {
        icon: "send",
        title: "Ship your card to us",
        body: "Post your card in a sealed envelope using the insured, tracked label we send you.",
        note: "Tip: freeze your card in your bank app first",
      },
      {
        icon: "chip",
        title: "We transfer your chip",
        body: "We gently steam-release your original chip intact and set it into a bimetal body, so both insert (chip) and swipe keep working.",
        note: "Steam extraction · bimetal build",
      },
      {
        icon: "truck",
        title: "Both cards returned",
        body: "Your new metal card and your original come back together, fully insured and tracked to your door.",
        note: "Priority insured shipping",
      },
    ],
  },
];

/**
 * Customer reviews. These are PLACEHOLDERS — replace with real quotes and keep
 * name / card / city / rating / date accurate (fake reviews are an ASCI/CCPA
 * risk, and real ones convert better). Add as many as you like; the wall grows.
 */
export type Testimonial = {
  quote: string;
  name: string;
  /** card + city, e.g. "Amex Platinum · Mumbai" */
  meta: string;
  /** 1–5; defaults to 5 */
  rating?: number;
  /** e.g. "May 2026" */
  date?: string;
  /** only true for genuine verified purchases */
  verified?: boolean;
};
export const TESTIMONIALS: Testimonial[] = [
  { quote: "Genuinely felt premium the moment it arrived. The weight is unreal — people notice it the second I pay.", name: "Aarav S.", meta: "Amex Platinum · Mumbai", rating: 5, date: "May 2026", verified: true },
  { quote: "Order to return took six days. Chip worked first time, no issues at any terminal.", name: "Ishita R.", meta: "Amex Gold · Bengaluru", rating: 5, date: "May 2026", verified: true },
  { quote: "I was nervous about sending my card, but the tracking and updates at every step made it completely stress-free.", name: "Kabir M.", meta: "Black Centurion · Delhi", rating: 5, date: "Apr 2026", verified: true },
  { quote: "People keep asking about it at dinner. Easily the best money I've spent this year.", name: "Naina K.", meta: "Black Centurion Forest · Hyderabad", rating: 5, date: "Apr 2026", verified: true },
  { quote: "Chose self-transfer — the kit and video made it a five-minute job, and my card never left my hands.", name: "Rohan D.", meta: "Amex Platinum · Pune", rating: 5, date: "Jun 2026", verified: true },
  { quote: "Insert payments work perfectly and the matte finish looks even better in person than on the site.", name: "Sneha P.", meta: "Amex Gold · Chennai", rating: 5, date: "May 2026", verified: true },
  { quote: "Beautiful card and a flawless chip. Took a day longer than I expected, but the team kept me posted throughout.", name: "Vikram J.", meta: "Amex Satellite · Gurugram", rating: 4, date: "Apr 2026", verified: true },
  { quote: "The engraving is razor-sharp and exactly like my original. Feels like a genuine bank-issued metal card.", name: "Ananya V.", meta: "Black Centurion · Kolkata", rating: 5, date: "Mar 2026", verified: true },
  { quote: "Support replied on WhatsApp within minutes. Smooth all the way from payment to delivery.", name: "Aditya N.", meta: "Amex Platinum · Ahmedabad", rating: 5, date: "Jun 2026", verified: true },
];

/** Star distribution (5★ → 1★) for the reviews summary. Set to your real figures. */
export const RATING_BREAKDOWN = [92, 6, 1, 1, 0];

export type Faq = { q: string; a: string };
export const FAQS: Faq[] = [
  { q: "How does the customisation process work?", a: "Choose your design and place your order. With self-transfer (recommended) we send you a metal card and a simple kit to move your original chip across yourself — your card never leaves you (about 2–4 days). Or let our team do it: post your card to us, we transfer it and ship it back insured (about 5–8 days). Either way your original chip is preserved, so insert (chip) payments work — and swipe too when our team does the full transfer. Tap-and-pay (contactless) isn't supported on metal cards." },
  { q: "Do metal cards support contactless (NFC) payments?", a: "No — tap-and-pay (contactless) is not supported on metal cards. The metal interferes with the NFC antenna needed for contactless, a limitation common to metal cards globally. Your card works for insert (chip) and online payments; swipe also works when our team does the full transfer. With self-transfer you move just the chip, so insert (chip) payments work." },
  { q: "What security measures do you have?", a: "Every card is processed in a secure, monitored facility. Your personal details are encrypted and never shared. We adhere to stringent data protection laws, and once your metal card is ready, all details associated with your original card are permanently erased from our system." },
  { q: "Is it safe to send my credit cards?", a: "Absolutely. We handle thousands of cards with the utmost care and discretion. Your card is tracked throughout the process, processed in a secure facility, and returned via insured shipping. We never store your card information after the transformation is complete." },
  { q: "How do I send my card?", a: "After you order, we email you simple instructions to post your card to us in a sealed envelope. We keep you updated at every step, and your new metal card is shipped back to you fully insured." },
  { q: "Can I send only the chip?", a: "Yes. Choose the self-transfer option and we'll include an adhesive kit and a full video guide with your metal card." },
  { q: "Return & cancellation?", a: "Cancel any time before you ship your card for a full refund. Our Razorpay Money-Back Promise covers a 100% refund on non-delivery or defects for all prepaid orders." },
];

/** Format paise → "₹4,999" (no decimals for premium feel). */
export function formatINR(paise: number): string {
  return PRODUCT.currencySymbol + Math.round(paise / 100).toLocaleString("en-IN");
}

/** Format paise → "₹4,999.00" when exact figures are needed. */
export function formatINRExact(paise: number): string {
  return (
    PRODUCT.currencySymbol +
    (paise / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  );
}

/** Rough no-cost EMI hint over 12 months. */
export function emiPerMonth(paise: number): string {
  return formatINR(Math.round(paise / 12));
}
