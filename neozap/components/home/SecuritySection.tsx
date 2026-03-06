import Image from "next/image";
import { IMAGE_SIZES } from "@/lib/image-sizes";

const securityFeatures = [
  {
    icon: "/images/s1.png",
    title: "SECURE TRANSFER",
    description:
      "Every card you send us is processed in a secure, monitored facility. We handle your cards with the utmost care and discretion.",
  },
  {
    icon: "/images/s2.svg",
    title: "ADVANCED TECHNOLOGY",
    description:
      "We use an advanced method that ensures your card's transformation is not just secure but also unique to our service.",
  },
  {
    icon: "/images/s3.avif",
    title: "DATA PROTECTION",
    description:
      "Your personal details are encrypted and never shared. We adhere to stringent data protection laws to ensure your information remains confidential.",
  },
  {
    icon: "/images/s4.png",
    title: "INNOVATIVE TECHNOLOGY",
    description:
      "We do not store your card information. Once your metal card is ready, all details associated with your original card are permanently erased from our system.",
  },
];

export default function SecuritySection() {
  return (
    <section className="relative w-full flex flex-col items-center px-4 py-16 overflow-hidden">

      {/* Title */}
      <h2 className="text-4xl md:text-5xl font-heading font-bold text-white mb-8 text-center">
        Your <span className="text-[#20c8a4]">Security</span>
      </h2>
      <p className="text-lg font-body text-gray-400 mb-12 text-center max-w-2xl mx-auto">
        Our secure credit card transformation process
      </p>

      {/* Security Features */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-8 text-center relative z-10 max-w-[1200px] w-full px-4">
        {securityFeatures.map((feature, index) => (
          <div
            key={index}
            className="group flex flex-col items-center p-6 border border-[#20c8a4]/40 rounded-lg transition-transform duration-300 ease-in-out hover:scale-105 hover:shadow-lg"
          >
            {/* Image */}
            <div className="relative w-24 h-24 mb-4 transition-transform duration-300 ease-in-out group-hover:scale-110">
              <Image
                src={feature.icon}
                alt={feature.title}
                fill
                sizes={IMAGE_SIZES.securityIcon}
                className="object-contain"
              />
            </div>
            {/* Title */}
            <h3 className="text-lg font-heading font-bold text-white mb-3">
              {feature.title}
            </h3>
            {/* Description */}
            <p className="text-sm font-body text-gray-300 leading-relaxed max-w-[280px]">
              {feature.description}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}
