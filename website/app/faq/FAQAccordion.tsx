"use client";

import { useState } from "react";
import { m, AnimatePresence } from "framer-motion";
import { FaChevronDown } from "react-icons/fa";

interface FAQ {
  question: string;
  answer: string;
}

interface FAQAccordionProps {
  faqs: FAQ[];
}

export default function FAQAccordion({ faqs }: FAQAccordionProps) {
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  const toggleFAQ = (index: number) => {
    setOpenIndex(openIndex === index ? null : index);
  };

  return (
    <div className="space-y-3">
      {faqs.map((faq, index) => (
        <div
          key={index}
          className="bg-gray-900/50 border border-gray-800 rounded-xl overflow-hidden"
        >
          <button
            onClick={() => toggleFAQ(index)}
            className="w-full flex items-center justify-between p-5 text-left hover:bg-gray-900/70 transition-colors"
            aria-expanded={openIndex === index}
          >
            <span className="text-white font-ui font-medium pr-4">
              {faq.question}
            </span>
            <m.span
              animate={{ rotate: openIndex === index ? 180 : 0 }}
              transition={{ duration: 0.2 }}
              className="flex-shrink-0"
            >
              <FaChevronDown className="text-[#DDBE64] text-sm" />
            </m.span>
          </button>

          <AnimatePresence initial={false}>
            {openIndex === index && (
              <m.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: "auto", opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.2, ease: "easeInOut" }}
              >
                <div className="px-5 pb-5 pt-0">
                  <p className="text-gray-400 font-body text-sm leading-relaxed">
                    {faq.answer}
                  </p>
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </div>
      ))}
    </div>
  );
}
