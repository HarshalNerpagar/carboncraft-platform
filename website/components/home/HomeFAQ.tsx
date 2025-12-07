"use client";

import { useState } from "react";
import Link from "next/link";

const faqData = [
  {
    question: "Is My Card Safe?",
    answer: "Yes, your card details are securely encrypted and protected.",
  },
  {
    question: "How Long Does It Take?",
    answer:
      "On average, the total turnaround time is 5-7 business days! Once you ship your card, it will take 2-4 days to arrive at our facility. We fulfil your order the SAME DAY or NEXT DAY as receiving! That's right! We specialize in quick service to ensure you are without your card for the least amount of time possible!",
  },
  {
    question: "How Does The Process Work?",
    answer:
      "You submit your request, and our system processes it securely and efficiently.",
  },
];

export default function HomeFAQ() {
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  const toggleFAQ = (index: number) => {
    setOpenIndex(openIndex === index ? null : index);
  };

  return (
    <div className="w-full flex flex-col items-center px-4 sm:px-6">
      {/* Clean FAQ Heading */}
      <div className="text-center mb-8 sm:mb-12">
        <h2 className="text-4xl md:text-5xl font-heading font-bold text-white mb-4">
          Quick <span className="text-[#DDBE64]">Answers</span>
        </h2>
        <p className="text-lg font-body text-gray-400 max-w-2xl">
          Common questions about our premium metal cards
        </p>
      </div>

      {/* Streamlined FAQ */}
      <div className="w-full max-w-3xl space-y-3 sm:space-y-4">
        {faqData.map((item, index) => (
          <div
            key={index}
            className="border border-gray-800 rounded-xl overflow-hidden hover:border-[#DDBE64]/30 transition-colors duration-200"
          >
            {/* Clean Question Button */}
            <button
              onClick={() => toggleFAQ(index)}
              className="w-full text-left flex justify-between items-center p-4 sm:p-6 bg-gray-900 hover:bg-gray-800 transition-colors duration-200 group"
            >
              <span className="font-ui font-medium text-white text-base sm:text-lg pr-4">
                {item.question}
              </span>
              <span
                className={`text-[#DDBE64] text-lg transition-transform duration-200 ${
                  openIndex === index ? "rotate-180" : "rotate-0"
                }`}
              >
                ▼
              </span>
            </button>

            {/* Clean Answer */}
            <div
              className={`overflow-hidden transition-all duration-300 ease-in-out bg-black ${
                openIndex === index ? "max-h-96 border-t border-gray-800" : "max-h-0"
              }`}
            >
              {openIndex === index && (
                <div className="p-4 sm:p-6">
                  <p className="text-gray-300 font-body text-base leading-relaxed">
                    {item.answer}
                  </p>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Simple Help Section */}
      <div className="mt-12 sm:mt-16 text-center">
        <p className="text-base font-body text-gray-400">
          Still have questions?{" "}
          <Link
            href="/faq"
            className="font-ui font-semibold text-[#DDBE64] hover:text-yellow-400 transition-colors"
          >
            View all FAQs
          </Link>
        </p>
      </div>
    </div>
  );
}
