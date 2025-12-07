import type { Metadata } from "next";
import { FaShieldAlt, FaLock, FaCreditCard, FaUserShield, FaCheckCircle } from "react-icons/fa";

export const metadata: Metadata = {
  title: "Your Security",
  description:
    "CarbonCraft Security - Learn about our advanced security measures, encrypted payments, and how we protect your credit card information during the customization process.",
  alternates: {
    canonical: "/security",
  },
};

const securityFeatures = [
  {
    icon: FaShieldAlt,
    title: "Bank-Grade Encryption",
    description:
      "All data transmitted through our website is protected with 256-bit SSL encryption, the same level of security used by leading financial institutions.",
  },
  {
    icon: FaLock,
    title: "Secure Payment Processing",
    description:
      "We partner with Razorpay, India's leading payment gateway, ensuring PCI-DSS compliant transactions. Your payment details are never stored on our servers.",
  },
  {
    icon: FaCreditCard,
    title: "Card Data Protection",
    description:
      "Your credit card information is handled with utmost care. We only require the last 4 digits for customization, and sensitive data is never photographed or stored.",
  },
  {
    icon: FaUserShield,
    title: "Privacy First",
    description:
      "Your personal information is never shared with third parties. We maintain strict data protection policies in compliance with CCPA and other privacy regulations.",
  },
];

const processSteps = [
  {
    step: 1,
    title: "Secure Order Placement",
    description:
      "Place your order through our encrypted checkout. Only necessary information is collected.",
  },
  {
    step: 2,
    title: "Safe Card Handling",
    description:
      "Your card is handled by trained professionals in a secure facility. No photographs are taken.",
  },
  {
    step: 3,
    title: "Professional Customization",
    description:
      "Expert craftsmen apply your chosen design using precision laser engraving technology.",
  },
  {
    step: 4,
    title: "Quality Verification",
    description:
      "Each card undergoes rigorous quality checks to ensure functionality is preserved.",
  },
  {
    step: 5,
    title: "Secure Delivery",
    description:
      "Your customized card is shipped in tamper-evident packaging via trusted courier partners.",
  },
];

export default function SecurityPage() {
  return (
    <div className="min-h-screen bg-black">
      {/* Hero Section */}
      <section className="relative py-20 px-4 overflow-hidden">
        {/* Background Glow */}
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-[#DDBE64] opacity-10 blur-[150px] rounded-full pointer-events-none" />

        <div className="relative z-10 max-w-4xl mx-auto text-center">
          <div className="inline-flex items-center justify-center w-20 h-20 bg-[#DDBE64]/10 border border-[#DDBE64]/30 rounded-full mb-8">
            <FaShieldAlt className="text-4xl text-[#DDBE64]" />
          </div>
          <h1 className="text-4xl md:text-5xl font-display font-bold text-white mb-6">
            Your Security is Our{" "}
            <span className="text-[#DDBE64]">Top Priority</span>
          </h1>
          <p className="text-lg text-gray-300 font-body max-w-2xl mx-auto leading-relaxed">
            At CarbonCraft, we understand the trust you place in us when sharing
            your credit card for customization. We employ industry-leading
            security measures to protect your sensitive information at every
            step.
          </p>
        </div>
      </section>

      {/* Security Features Grid */}
      <section className="py-16 px-4 bg-gray-900/30">
        <div className="max-w-6xl mx-auto">
          <h2 className="text-2xl md:text-3xl font-heading font-bold text-white text-center mb-12">
            How We Protect You
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {securityFeatures.map((feature, index) => (
              <div
                key={index}
                className="bg-black/50 border border-[#DDBE64]/20 rounded-xl p-6 hover:border-[#DDBE64]/40 transition-colors"
              >
                <div className="flex items-start gap-4">
                  <div className="flex-shrink-0 w-12 h-12 bg-[#DDBE64]/10 rounded-lg flex items-center justify-center">
                    <feature.icon className="text-xl text-[#DDBE64]" />
                  </div>
                  <div>
                    <h3 className="text-lg font-ui font-semibold text-white mb-2">
                      {feature.title}
                    </h3>
                    <p className="text-gray-400 font-body text-sm leading-relaxed">
                      {feature.description}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Secure Process Section */}
      <section className="py-16 px-4">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl md:text-3xl font-heading font-bold text-white text-center mb-4">
            Our Secure Process
          </h2>
          <p className="text-gray-400 font-body text-center mb-12 max-w-2xl mx-auto">
            Every step of our customization process is designed with your
            security in mind.
          </p>

          <div className="space-y-6">
            {processSteps.map((step, index) => (
              <div
                key={index}
                className="flex items-start gap-4 bg-gray-900/50 border border-gray-800 rounded-xl p-5 hover:border-[#DDBE64]/30 transition-colors"
              >
                <div className="flex-shrink-0 w-10 h-10 bg-[#DDBE64] rounded-full flex items-center justify-center">
                  <span className="text-black font-ui font-bold text-sm">
                    {step.step}
                  </span>
                </div>
                <div>
                  <h3 className="text-lg font-ui font-semibold text-white mb-1">
                    {step.title}
                  </h3>
                  <p className="text-gray-400 font-body text-sm">
                    {step.description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Trust Badges Section */}
      <section className="py-16 px-4 bg-gray-900/30">
        <div className="max-w-4xl mx-auto text-center">
          <h2 className="text-2xl md:text-3xl font-heading font-bold text-white mb-8">
            Trusted by Thousands
          </h2>
          <div className="flex flex-wrap justify-center gap-6 mb-10">
            <div className="flex items-center gap-2 bg-black/50 border border-gray-700 rounded-full px-5 py-3">
              <FaCheckCircle className="text-green-500" />
              <span className="text-gray-300 font-ui text-sm">
                5000+ Happy Customers
              </span>
            </div>
            <div className="flex items-center gap-2 bg-black/50 border border-gray-700 rounded-full px-5 py-3">
              <FaCheckCircle className="text-green-500" />
              <span className="text-gray-300 font-ui text-sm">
                PCI-DSS Compliant
              </span>
            </div>
            <div className="flex items-center gap-2 bg-black/50 border border-gray-700 rounded-full px-5 py-3">
              <FaCheckCircle className="text-green-500" />
              <span className="text-gray-300 font-ui text-sm">
                256-bit SSL Encrypted
              </span>
            </div>
            <div className="flex items-center gap-2 bg-black/50 border border-gray-700 rounded-full px-5 py-3">
              <FaCheckCircle className="text-green-500" />
              <span className="text-gray-300 font-ui text-sm">
                100% Secure Payments
              </span>
            </div>
          </div>

          <p className="text-gray-400 font-body max-w-2xl mx-auto">
            We&apos;re committed to maintaining the highest standards of
            security. If you have any questions about our security practices,
            please don&apos;t hesitate to{" "}
            <a
              href="/contact"
              className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
            >
              contact us
            </a>
            .
          </p>
        </div>
      </section>

      {/* FAQ Section */}
      <section className="py-16 px-4">
        <div className="max-w-3xl mx-auto">
          <h2 className="text-2xl font-heading font-bold text-white text-center mb-8">
            Security FAQs
          </h2>
          <div className="space-y-4">
            <div className="bg-gray-900/50 border border-gray-800 rounded-xl p-5">
              <h3 className="text-white font-ui font-semibold mb-2">
                Is it safe to send my credit card for customization?
              </h3>
              <p className="text-gray-400 font-body text-sm">
                Absolutely. Your card is handled by trained professionals who
                follow strict security protocols. We never photograph sensitive
                details and your card is returned via secure, tracked shipping.
              </p>
            </div>
            <div className="bg-gray-900/50 border border-gray-800 rounded-xl p-5">
              <h3 className="text-white font-ui font-semibold mb-2">
                Do you store my payment information?
              </h3>
              <p className="text-gray-400 font-body text-sm">
                No. All payments are processed through Razorpay, and we never
                store your complete card details on our servers. Only the last 4
                digits are kept for order reference.
              </p>
            </div>
            <div className="bg-gray-900/50 border border-gray-800 rounded-xl p-5">
              <h3 className="text-white font-ui font-semibold mb-2">
                What happens to my data after the order is complete?
              </h3>
              <p className="text-gray-400 font-body text-sm">
                We retain only essential order information for warranty and
                support purposes. You can request deletion of your data at any
                time by contacting our support team.
              </p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
