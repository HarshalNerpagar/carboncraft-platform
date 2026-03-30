import type { Metadata } from "next";
import Link from "next/link";
import { FaEnvelope, FaPhone, FaMapMarkerAlt, FaClock, FaWhatsapp, FaInstagram } from "react-icons/fa";

export const metadata: Metadata = {
  title: "Contact Us",
  description:
    "Get in touch with CarbonCraft - We're here to help with your premium metal card customization needs. Email, phone, or visit us.",
  alternates: {
    canonical: "/contact",
  },
};

const contactMethods = [
  {
    icon: FaEnvelope,
    title: "Email",
    value: "support@carboncraft.in",
    href: "mailto:support@carboncraft.in",
    description: "For general inquiries and support",
  },
  {
    icon: FaPhone,
    title: "Phone",
    value: "+91 8421373429",
    href: "tel:+918421373429",
    description: "Available during business hours",
  },
  {
    icon: FaWhatsapp,
    title: "WhatsApp",
    value: "+91 8999010753",
    href: "https://wa.me/918999010753",
    description: "Quick responses via WhatsApp",
  },
  {
    icon: FaInstagram,
    title: "Instagram",
    value: "@carboncraft.in",
    href: "https://instagram.com/carboncraft.in",
    description: "DM us on Instagram",
  },
];

export default function ContactPage() {
  return (
    <div className="min-h-screen bg-black">
      {/* Hero Section */}
      <section className="relative py-20 px-4 overflow-hidden">
        {/* Background Glow */}
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-[#DDBE64] opacity-10 blur-[150px] rounded-full pointer-events-none" />

        <div className="relative z-10 max-w-4xl mx-auto text-center">
          <h1 className="text-4xl md:text-5xl font-display font-bold text-white mb-6">
            Get in <span className="text-[#DDBE64]">Touch</span>
          </h1>
          <p className="text-lg text-gray-300 font-body max-w-2xl mx-auto leading-relaxed">
            Have questions about our premium metal card customization? We&apos;re
            here to help. Reach out through any of the channels below.
          </p>
        </div>
      </section>

      {/* Contact Methods Grid */}
      <section className="py-12 px-4">
        <div className="max-w-5xl mx-auto">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {contactMethods.map((method, index) => (
              <a
                key={index}
                href={method.href}
                target={method.href.startsWith("http") ? "_blank" : undefined}
                rel={method.href.startsWith("http") ? "noopener noreferrer" : undefined}
                className="bg-gray-900/50 border border-gray-800 hover:border-[#DDBE64]/50 rounded-xl p-6 text-center transition-all hover:bg-gray-900/70 group"
              >
                <div className="inline-flex items-center justify-center w-14 h-14 bg-[#DDBE64]/10 rounded-full mb-4 group-hover:bg-[#DDBE64]/20 transition-colors">
                  <method.icon className="text-2xl text-[#DDBE64]" />
                </div>
                <h3 className="text-white font-ui font-semibold mb-1">
                  {method.title}
                </h3>
                <p className="text-[#DDBE64] font-body text-sm mb-2">
                  {method.value}
                </p>
                <p className="text-gray-500 font-body text-xs">
                  {method.description}
                </p>
              </a>
            ))}
          </div>
        </div>
      </section>

      {/* Business Hours & Address */}
      <section className="py-12 px-4 bg-gray-900/30">
        <div className="max-w-5xl mx-auto">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            {/* Business Hours */}
            <div className="bg-black/50 border border-gray-800 rounded-xl p-6">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 bg-[#DDBE64]/10 rounded-lg flex items-center justify-center">
                  <FaClock className="text-[#DDBE64]" />
                </div>
                <h2 className="text-xl font-heading font-semibold text-white">
                  Business Hours
                </h2>
              </div>
              <div className="space-y-3 font-body text-sm">
                <div className="flex justify-between items-center py-2 border-b border-gray-800">
                  <span className="text-gray-400">Monday - Friday</span>
                  <span className="text-white">10:00 AM - 7:00 PM</span>
                </div>
                <div className="flex justify-between items-center py-2 border-b border-gray-800">
                  <span className="text-gray-400">Saturday</span>
                  <span className="text-white">10:00 AM - 5:00 PM</span>
                </div>
                <div className="flex justify-between items-center py-2">
                  <span className="text-gray-400">Sunday</span>
                  <span className="text-gray-500">Closed</span>
                </div>
              </div>
              <p className="text-gray-500 text-xs mt-4">
                * All times are in Indian Standard Time (IST)
              </p>
            </div>

            {/* Address */}
            <div className="bg-black/50 border border-gray-800 rounded-xl p-6">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 bg-[#DDBE64]/10 rounded-lg flex items-center justify-center">
                  <FaMapMarkerAlt className="text-[#DDBE64]" />
                </div>
                <h2 className="text-xl font-heading font-semibold text-white">
                  Our Address
                </h2>
              </div>
              <address className="not-italic text-gray-300 font-body text-sm leading-relaxed mb-4">
                Flat No. 203, 2nd floor,
                <br />
                Geeta Gokulam Apt, Block No. 502,
                <br />
                near Jatra Hotel, Vrindavan Nagar,
                <br />
                Nashik, Maharashtra 422006
                <br />
                India
              </address>
              <a
                href="https://maps.google.com/?q=carboncraft.in"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 text-[#DDBE64] hover:text-yellow-400 font-ui text-sm transition-colors"
              >
                View on Google Maps
                <svg
                  className="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
                  />
                </svg>
              </a>
            </div>
          </div>
        </div>
      </section>

      {/* Quick Actions */}
      <section className="py-16 px-4">
        <div className="max-w-3xl mx-auto text-center">
          <h2 className="text-2xl font-heading font-bold text-white mb-4">
            Ready to Get Started?
          </h2>
          <p className="text-gray-400 font-body mb-8">
            Explore our premium metal cards or reach out to discuss
            your custom design.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <Link
              href="/products"
              className="btn-premium px-8 py-4 w-full sm:w-auto inline-block text-center"
            >
              View Products
            </Link>
            <a
              href="https://wa.me/918999010753"
              target="_blank"
              rel="noopener noreferrer"
              className="border border-[#DDBE64]/50 text-[#DDBE64] px-8 py-4 rounded-full font-ui font-medium hover:bg-[#DDBE64]/10 transition-all w-full sm:w-auto inline-block text-center"
            >
              WhatsApp Us
            </a>
          </div>
        </div>
      </section>

      {/* FAQ Reminder */}
      <section className="py-12 px-4 bg-gray-900/30">
        <div className="max-w-2xl mx-auto text-center">
          <p className="text-gray-400 font-body">
            Looking for quick answers? Check out our{" "}
            <Link
              href="/faq"
              className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
            >
              Frequently Asked Questions
            </Link>{" "}
            page.
          </p>
        </div>
      </section>
    </div>
  );
}
