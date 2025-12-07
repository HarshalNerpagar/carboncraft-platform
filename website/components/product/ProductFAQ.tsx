"use client";

import { useState } from "react";
import { m, AnimatePresence } from "framer-motion";

interface FAQItem {
  question: string;
  answer: string | React.ReactNode;
}

const productFAQs: FAQItem[] = [
  {
    question: "Product Features",
    answer: (
      <ul className="space-y-2">
        <li className="flex items-start gap-2">
          <span className="text-[#DDBE64] mt-1">•</span>
          <span>Premium stainless steel construction with mirror finish</span>
        </li>
        <li className="flex items-start gap-2">
          <span className="text-[#DDBE64] mt-1">•</span>
          <span>Precision laser engraving that never fades</span>
        </li>
        <li className="flex items-start gap-2">
          <span className="text-[#DDBE64] mt-1">•</span>
          <span>Standard credit card dimensions (85.6mm × 53.98mm)</span>
        </li>
        <li className="flex items-start gap-2">
          <span className="text-[#DDBE64] mt-1">•</span>
          <span>Compatible with all chip-enabled terminals</span>
        </li>
        <li className="flex items-start gap-2">
          <span className="text-[#DDBE64] mt-1">•</span>
          <span>Scratch-resistant surface coating</span>
        </li>
      </ul>
    ),
  },
  {
    question: "Shipping & Process",
    answer: (
      <div className="space-y-3">
        <p>
          <strong className="text-white">Processing Time:</strong> Your card is
          crafted within 2-3 business days after order confirmation.
        </p>
        <p>
          <strong className="text-white">Delivery:</strong> Standard shipping
          takes 3-5 business days. Express shipping available at checkout.
        </p>
        <p>
          <strong className="text-white">Tracking:</strong> You&apos;ll receive
          tracking information via email once your order ships.
        </p>
        <p>
          <strong className="text-white">PAN India Delivery:</strong> We deliver
          to all pin codes across India.
        </p>
      </div>
    ),
  },
  {
    question: "Safety & Card Care",
    answer: (
      <div className="space-y-3">
        <p>
          <strong className="text-white">Your Card Data is Safe:</strong> We
          only transfer the chip and magnetic stripe from your existing card.
          Your bank details remain completely secure.
        </p>
        <p>
          <strong className="text-white">Care Instructions:</strong>
        </p>
        <ul className="space-y-1 pl-4">
          <li>• Clean with a soft, dry cloth</li>
          <li>• Avoid exposure to extreme temperatures</li>
          <li>• Store in the provided protective sleeve</li>
          <li>• Do not bend or apply excessive pressure</li>
        </ul>
        <p>
          <strong className="text-white">Warranty:</strong> All cards come with
          a 6-month manufacturing defect warranty.
        </p>
      </div>
    ),
  },
  {
    question: "How It Works",
    answer: (
      <div className="space-y-3">
        <div className="flex items-start gap-3">
          <span className="flex-shrink-0 w-6 h-6 bg-[#DDBE64] rounded-full flex items-center justify-center text-black text-sm font-bold">
            1
          </span>
          <p>
            <strong className="text-white">Order:</strong> Choose your design
            and complete checkout
          </p>
        </div>
        <div className="flex items-start gap-3">
          <span className="flex-shrink-0 w-6 h-6 bg-[#DDBE64] rounded-full flex items-center justify-center text-black text-sm font-bold">
            2
          </span>
          <p>
            <strong className="text-white">Send Card:</strong> Mail us your
            existing credit/debit card
          </p>
        </div>
        <div className="flex items-start gap-3">
          <span className="flex-shrink-0 w-6 h-6 bg-[#DDBE64] rounded-full flex items-center justify-center text-black text-sm font-bold">
            3
          </span>
          <p>
            <strong className="text-white">Crafting:</strong> We transfer your
            chip to the new metal card
          </p>
        </div>
        <div className="flex items-start gap-3">
          <span className="flex-shrink-0 w-6 h-6 bg-[#DDBE64] rounded-full flex items-center justify-center text-black text-sm font-bold">
            4
          </span>
          <p>
            <strong className="text-white">Delivery:</strong> Receive your
            premium metal card
          </p>
        </div>
      </div>
    ),
  },
];

export default function ProductFAQ() {
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  const toggleSection = (index: number) => {
    setOpenIndex(openIndex === index ? null : index);
  };

  return (
    <div className="space-y-3">
      <h3 className="text-lg font-heading font-semibold text-white mb-4">
        Product Information
      </h3>

      {productFAQs.map((faq, index) => (
        <div
          key={index}
          className="border border-gray-700 rounded-xl overflow-hidden"
        >
          <button
            onClick={() => toggleSection(index)}
            className="w-full flex items-center justify-between p-4 text-left bg-gray-800/50 hover:bg-gray-800 transition-colors"
          >
            <span className="font-ui font-semibold text-white">
              {faq.question}
            </span>
            <m.span
              animate={{ rotate: openIndex === index ? 180 : 0 }}
              transition={{ duration: 0.2 }}
              className="text-[#DDBE64]"
            >
              <svg
                className="w-5 h-5"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M19 9l-7 7-7-7"
                />
              </svg>
            </m.span>
          </button>

          <AnimatePresence>
            {openIndex === index && (
              <m.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: "auto", opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.2 }}
                className="overflow-hidden"
              >
                <div className="p-4 bg-gray-900/50 text-gray-300 text-sm leading-relaxed">
                  {faq.answer}
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </div>
      ))}
    </div>
  );
}
