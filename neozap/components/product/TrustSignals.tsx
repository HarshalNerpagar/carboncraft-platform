"use client";

import { m } from "framer-motion";

const trustItems = [
  {
    icon: (
      <svg className="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4" />
      </svg>
    ),
    titleTop: "FAST",
    titleBottom: "SHIPPING",
  },
  {
    icon: (
      <svg className="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
      </svg>
    ),
    titleTop: "PATENTED",
    titleBottom: "PROCESS",
  },
  {
    icon: (
      <svg className="w-7 h-7" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
    titleTop: "ONLINE",
    titleBottom: "SUPPORT",
  },
];

export default function TrustSignals() {
  return (
    <m.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay: 0.2 }}
      className="py-8 px-6 bg-[#0a0a0a] rounded-2xl border border-[#20c8a4]/20"
    >
      <div className="flex items-center justify-around">
        {trustItems.map((item, index) => (
          <div key={index} className="flex flex-col items-center text-center">
            {/* Icon Circle */}
            <div className="w-16 h-16 sm:w-20 sm:h-20 rounded-full border-2 border-[#20c8a4]/40 bg-[#20c8a4]/5 flex items-center justify-center text-[#20c8a4] mb-4 shadow-[0_0_20px_rgba(221,190,100,0.15)]">
              {item.icon}
            </div>
            {/* Title */}
            <div className="space-y-0.5">
              <p className="text-white font-bold text-sm sm:text-base tracking-wide">
                {item.titleTop}
              </p>
              <p className="text-[#20c8a4] font-bold text-sm sm:text-base tracking-wide">
                {item.titleBottom}
              </p>
            </div>
          </div>
        ))}
      </div>
    </m.div>
  );
}
