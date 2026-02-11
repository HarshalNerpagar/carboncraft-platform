"use client";

import Script from "next/script";

// Calendly URL - CarbonCraft appointment booking
const CALENDLY_URL = "https://calendly.com/kingkong8720051392004/in-person-card-conversion-appointment";

export default function CalendlyEmbed() {
  return (
    <div className="calendly-container">
      <Script
        src="https://assets.calendly.com/assets/external/widget.js"
        strategy="lazyOnload"
      />

      <div
        className="calendly-inline-widget"
        data-url={`${CALENDLY_URL}?hide_gdpr_banner=1&background_color=0a0a0a&text_color=ffffff&primary_color=ddbe64`}
        style={{ minWidth: "320px", height: "700px" }}
      />

      {/* Fallback link if widget doesn't load */}
      <noscript>
        <p className="text-center text-gray-400 font-body py-8">
          JavaScript is required to load the scheduling widget.{" "}
          <a
            href={CALENDLY_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
          >
            Click here to schedule directly on Calendly
          </a>
          .
        </p>
      </noscript>

      <style jsx>{`
        .calendly-container {
          border-radius: 12px;
          overflow: hidden;
          background: #0a0a0a;
        }

        .calendly-inline-widget {
          border-radius: 12px;
        }
      `}</style>
    </div>
  );
}
