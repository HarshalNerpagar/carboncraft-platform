import type { Metadata } from "next";
import CalendlyEmbed from "./CalendlyEmbed";
import { FaCalendarAlt, FaVideo, FaClock, FaCheckCircle } from "react-icons/fa";

export const metadata: Metadata = {
  title: "Schedule Appointment",
  description:
    "Book a free consultation with CarbonCraft - Discuss your custom metal card design, ask questions, and get personalized recommendations.",
  alternates: {
    canonical: "/schedule",
  },
};

const benefits = [
  {
    icon: FaVideo,
    title: "Free Video Consultation",
    description: "15-minute call to discuss your requirements",
  },
  {
    icon: FaCalendarAlt,
    title: "Flexible Scheduling",
    description: "Choose a time that works for you",
  },
  {
    icon: FaClock,
    title: "Quick Response",
    description: "Confirmation within minutes",
  },
  {
    icon: FaCheckCircle,
    title: "No Obligation",
    description: "Get answers before you commit",
  },
];

export default function SchedulePage() {
  return (
    <div className="min-h-screen bg-black">
      {/* Hero Section */}
      <section className="relative py-16 px-4 overflow-hidden">
        {/* Background Glow */}
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-96 h-96 bg-[#DDBE64] opacity-10 blur-[150px] rounded-full pointer-events-none" />

        <div className="relative z-10 max-w-4xl mx-auto text-center">
          <div className="inline-flex items-center justify-center w-16 h-16 bg-[#DDBE64]/10 border border-[#DDBE64]/30 rounded-full mb-6">
            <FaCalendarAlt className="text-2xl text-[#DDBE64]" />
          </div>
          <h1 className="text-4xl md:text-5xl font-display font-bold text-white mb-6">
            Schedule a{" "}
            <span className="text-[#DDBE64]">Free Consultation</span>
          </h1>
          <p className="text-lg text-gray-300 font-body max-w-2xl mx-auto leading-relaxed">
            Have questions about our premium metal card customization? Book a
            free 15-minute video call with our team to discuss your
            requirements.
          </p>
        </div>
      </section>

      {/* Benefits Grid */}
      <section className="py-8 px-4">
        <div className="max-w-4xl mx-auto">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {benefits.map((benefit, index) => (
              <div
                key={index}
                className="bg-gray-900/50 border border-gray-800 rounded-xl p-4 text-center"
              >
                <div className="inline-flex items-center justify-center w-10 h-10 bg-[#DDBE64]/10 rounded-full mb-3">
                  <benefit.icon className="text-lg text-[#DDBE64]" />
                </div>
                <h3 className="text-white font-ui font-semibold text-sm mb-1">
                  {benefit.title}
                </h3>
                <p className="text-gray-500 font-body text-xs">
                  {benefit.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Calendly Widget */}
      <section className="py-12 px-4">
        <div className="max-w-4xl mx-auto">
          <div className="bg-gray-900/30 border border-gray-800 rounded-2xl p-4 md:p-8">
            <h2 className="text-xl font-heading font-bold text-white text-center mb-6">
              Choose a Time That Works for You
            </h2>
            <CalendlyEmbed />
          </div>
        </div>
      </section>

      {/* Alternative Contact */}
      <section className="py-12 px-4 bg-gray-900/30">
        <div className="max-w-2xl mx-auto text-center">
          <h2 className="text-xl font-heading font-bold text-white mb-4">
            Prefer to Chat Instead?
          </h2>
          <p className="text-gray-400 font-body mb-6">
            No problem! Reach out to us directly via WhatsApp or email for quick
            answers to your questions.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <a
              href="https://wa.me/918421373429"
              target="_blank"
              rel="noopener noreferrer"
              className="btn-premium px-8 py-4 w-full sm:w-auto inline-block text-center"
            >
              WhatsApp Us
            </a>
            <a
              href="mailto:support@carboncraft.in"
              className="border border-[#DDBE64]/50 text-[#DDBE64] px-8 py-4 rounded-full font-ui font-medium hover:bg-[#DDBE64]/10 transition-all w-full sm:w-auto inline-block text-center"
            >
              Send Email
            </a>
          </div>
        </div>
      </section>
    </div>
  );
}
