"use client";

import Image from "next/image";
import { Timeline } from "@/components/ui/Timeline";
import { IMAGE_SIZES, BLUR_DATA_URL } from "@/lib/image-sizes";

const timelineData = [
  {
    title: (
      <span className="text-white font-heading font-bold">
        Choose Your Card Design
      </span>
    ),
    content: (
      <div>
        <p className="text-lg font-body text-gray-400 leading-relaxed mb-6">
          Pick from our pre-made designs or use our interactive card builder and
          select your metal, design, and placement for a truly unique,
          personalized card
        </p>
        <div className="md:ml-32 mx-auto">
          <Image
            src="/images/step1.webp"
            alt="Choose your card design"
            width={500}
            height={500}
            sizes={IMAGE_SIZES.timelineImage}
            className="rounded-lg object-cover"
            placeholder="blur"
            blurDataURL={BLUR_DATA_URL}
          />
        </div>
      </div>
    ),
  },
  {
    title: (
      <span className="text-white font-heading font-bold">
        Complete Order Details
      </span>
    ),
    content: (
      <div>
        <p className="text-lg font-body text-gray-400 leading-relaxed mb-6">
          Wait for your email confirmation which contains shipping instructions
          to mail in your card, we recommend locking/freezing your card prior to
          shipping.
        </p>
        <div className="md:ml-32 mx-auto">
          <Image
            src="/images/step2.webp"
            alt="Complete order details"
            width={400}
            height={400}
            sizes={IMAGE_SIZES.timelineImage}
            className="rounded-lg object-cover mt-20"
            placeholder="blur"
            blurDataURL={BLUR_DATA_URL}
          />
        </div>
      </div>
    ),
  },
  {
    title: (
      <span className="text-white font-heading font-bold">
        We Craft Your Premium Card
      </span>
    ),
    content: (
      <div>
        <p className="text-lg font-body text-gray-400 leading-relaxed mb-6">
          Once we receive your old card, we create &amp; transfer the data over to
          your new metal credit card. This is a 1–2 day turnaround process,
          which is 100% safe and secure.
        </p>
        <div className="md:ml-36 mx-auto">
          <Image
            src="/images/step3.webp"
            alt="Crafting your premium card"
            width={350}
            height={350}
            sizes={IMAGE_SIZES.timelineImage}
            className="rounded-lg object-cover mt-20"
            placeholder="blur"
            blurDataURL={BLUR_DATA_URL}
          />
        </div>
      </div>
    ),
  },
  {
    title: (
      <span className="text-white font-heading font-bold">
        Receive Your Premium Card
      </span>
    ),
    content: (
      <div>
        <p className="text-lg font-body text-gray-400 leading-relaxed mb-6">
          All orders include priority shipping back to you. Both your old &amp; new
          card will be shipped to you and should take no more than 2–3 business
          days for you to receive.
        </p>
        <div className="md:ml-40 mx-auto">
          <Image
            src="/images/step4.webp"
            alt="Receive your premium card"
            width={400}
            height={400}
            sizes={IMAGE_SIZES.timelineImage}
            className="rounded-lg object-cover mt-16"
            placeholder="blur"
            blurDataURL={BLUR_DATA_URL}
          />
        </div>
      </div>
    ),
  },
];

export default function HowItWorks() {
  return (
    <div className="w-full">
      <Timeline data={timelineData} />
    </div>
  );
}
