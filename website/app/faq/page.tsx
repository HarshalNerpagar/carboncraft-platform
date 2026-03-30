import type { Metadata } from "next";
import FAQAccordion from "./FAQAccordion";

export const metadata: Metadata = {
  title: "Frequently Asked Questions",
  description:
    "Find answers to common questions about CarbonCraft premium metal card customization - ordering, customization, delivery, payment, and more.",
  alternates: {
    canonical: "/faq",
  },
};

// FAQ data
const faqCategories = [
  {
    category: "Ordering & Customization",
    faqs: [
      {
        question: "How does the customization process work?",
        answer:
          "After placing your order, you'll receive a shipping label to send us your card. Our expert craftsmen will apply your chosen design using precision laser engraving, then ship the finished card back to you within 5-7 business days.",
      },
      {
        question: "What types of cards can be customized?",
        answer:
          "We can customize most credit and debit cards made of plastic or metal. This includes cards from major banks like HDFC, ICICI, SBI, Axis, and international cards from Visa, Mastercard, and American Express. Some chip-only cards may have restrictions.",
      },
      {
        question: "Will customization affect my card's functionality?",
        answer:
          "No, our precision laser engraving process is designed to be non-invasive. The chip, magnetic stripe, and contactless features remain fully functional. We test every card before shipping to ensure it works perfectly.",
      },
      {
        question: "Can I choose a custom design?",
        answer:
          "Yes! While we offer a range of premium pre-designed templates, you can also request a fully custom design. Contact us with your design ideas, and our team will work with you to create something unique.",
      },
    ],
  },
  {
    category: "Shipping & Delivery",
    faqs: [
      {
        question: "How long does the entire process take?",
        answer:
          "The typical turnaround time is 7-10 business days from when we receive your card. This includes 2-3 days for customization and 5-7 days for return shipping. Express options are available for urgent orders.",
      },
      {
        question: "Is shipping free?",
        answer:
          "Yes, we offer free priority shipping on all orders within India. Your card is shipped in tamper-evident, secure packaging via trusted courier partners with full tracking.",
      },
      {
        question: "Do you ship internationally?",
        answer:
          "Currently, we only ship within India. We're working on expanding our services internationally. Sign up for our newsletter to be notified when international shipping becomes available.",
      },
      {
        question: "How do I track my order?",
        answer:
          "Once your order is shipped, you'll receive an email with tracking details. You can also track your order by logging into your account or contacting our support team with your order number.",
      },
    ],
  },
  {
    category: "Payment & Pricing",
    faqs: [
      {
        question: "What payment methods do you accept?",
        answer:
          "We accept all major payment methods including credit/debit cards (Visa, Mastercard, RuPay), UPI, net banking, and popular wallets like Paytm, PhonePe, and Google Pay. All payments are processed securely through Razorpay.",
      },
      {
        question: "Is my payment information secure?",
        answer:
          "Absolutely. We use Razorpay, India's leading payment gateway, which is PCI-DSS compliant. Your payment details are encrypted and never stored on our servers.",
      },
      {
        question: "Do you offer EMI options?",
        answer:
          "Yes, we offer no-cost EMI options on orders above Rs. 3,000 for select bank cards. EMI options will be displayed during checkout if your card is eligible.",
      },
      {
        question: "What is your refund policy?",
        answer:
          "We offer a 30-day money-back guarantee. If you're not satisfied with your purchase, you can return it within 30 days for a full refund. Please see our Refund Policy page for complete details.",
      },
    ],
  },
  {
    category: "Security & Privacy",
    faqs: [
      {
        question: "Is it safe to send my credit card?",
        answer:
          "Yes, your card is handled by trained professionals who follow strict security protocols. We never photograph sensitive details, and your card is shipped via secure, tracked courier with tamper-evident packaging.",
      },
      {
        question: "Do you store my card information?",
        answer:
          "No. We only require the last 4 digits of your card for order reference. Your full card number, CVV, and other sensitive details are never stored or photographed.",
      },
      {
        question: "What security measures do you have?",
        answer:
          "We employ bank-grade 256-bit SSL encryption for all data transmission, PCI-DSS compliant payment processing, secure handling facilities, and strict employee access controls. Visit our Security page for more details.",
      },
      {
        question: "Can I trust CarbonCraft?",
        answer:
          "We've successfully customized cards for over 5,000 satisfied customers. We're a registered business in India with verified social media presence. Check our reviews on Instagram and Google to see what our customers say.",
      },
    ],
  },
  {
    category: "Product & Features",
    faqs: [
      {
        question: "Do metal cards support contactless (NFC) payments?",
        answer:
          "Metal cards are designed for durability and a premium feel. Due to the nature of metal construction, contactless (NFC) functionality is not included. However, all cards work seamlessly with chip and swipe transactions.",
      },
    ],
  },
];

// Generate FAQPage structured data
function generateFAQSchema() {
  const allFaqs = faqCategories.flatMap((cat) => cat.faqs);

  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    "@id": "https://carboncraft.in/faq#faqpage",
    name: "CarbonCraft FAQ - Premium Metal Card Questions",
    description:
      "Frequently asked questions about CarbonCraft premium metal card customization service.",
    mainEntity: allFaqs.map((faq, index) => ({
      "@type": "Question",
      "@id": `https://carboncraft.in/faq#question-${index + 1}`,
      name: faq.question,
      acceptedAnswer: {
        "@type": "Answer",
        text: faq.answer,
      },
    })),
  };
}

// Generate Breadcrumb structured data
function generateBreadcrumbSchema() {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Home",
        item: "https://carboncraft.in",
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "FAQ",
        item: "https://carboncraft.in/faq",
      },
    ],
  };
}

export default function FAQPage() {
  const faqSchema = generateFAQSchema();
  const breadcrumbSchema = generateBreadcrumbSchema();

  return (
    <div className="min-h-screen bg-black">
      {/* Structured Data */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(faqSchema) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbSchema) }}
      />

      {/* Hero Section */}
      <section className="relative py-20 px-4 overflow-hidden">
        {/* Background Glow */}
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-[#DDBE64] opacity-10 blur-[150px] rounded-full pointer-events-none" />

        <div className="relative z-10 max-w-4xl mx-auto text-center">
          <h1 className="text-4xl md:text-5xl font-display font-bold text-white mb-6">
            Frequently Asked{" "}
            <span className="text-[#DDBE64]">Questions</span>
          </h1>
          <p className="text-lg text-gray-300 font-body max-w-2xl mx-auto leading-relaxed">
            Find answers to common questions about our premium metal card
            customization service.
          </p>
        </div>
      </section>

      {/* FAQ Categories */}
      <section className="py-12 px-4">
        <div className="max-w-3xl mx-auto">
          {faqCategories.map((category, categoryIndex) => (
            <div key={categoryIndex} className="mb-12">
              <h2 className="text-xl font-heading font-bold text-[#DDBE64] mb-6 pb-2 border-b border-[#DDBE64]/20">
                {category.category}
              </h2>
              <FAQAccordion faqs={category.faqs} />
            </div>
          ))}
        </div>
      </section>

      {/* Still Have Questions */}
      <section className="py-16 px-4 bg-gray-900/30">
        <div className="max-w-2xl mx-auto text-center">
          <h2 className="text-2xl font-heading font-bold text-white mb-4">
            Still Have Questions?
          </h2>
          <p className="text-gray-400 font-body mb-8">
            Can&apos;t find the answer you&apos;re looking for? Our support team
            is here to help.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <a
              href="mailto:support@carboncraft.in"
              className="btn-premium px-8 py-4 w-full sm:w-auto inline-block text-center"
            >
              Email Support
            </a>
            <a
              href="https://wa.me/918421373429"
              target="_blank"
              rel="noopener noreferrer"
              className="border border-[#DDBE64]/50 text-[#DDBE64] px-8 py-4 rounded-full font-ui font-medium hover:bg-[#DDBE64]/10 transition-all w-full sm:w-auto inline-block text-center"
            >
              WhatsApp Us
            </a>
          </div>
        </div>
      </section>
    </div>
  );
}
