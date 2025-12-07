import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Refund & Cancellation Policy",
  description:
    "CarbonCraft Refund and Cancellation Policy - Learn about our 30-day money-back guarantee and hassle-free return process for premium metal cards.",
  alternates: {
    canonical: "/refund-policy",
  },
};

export default function RefundPolicyPage() {
  return (
    <div className="min-h-screen bg-black py-12">
      <div className="text-gray-400 px-6 py-12 max-w-5xl mx-auto">
        <h1 className="text-4xl font-display font-bold mb-6 text-center text-white">
          Refund &amp; Cancellation Policy
        </h1>

        <div className="space-y-8 text-justify text-base leading-7 font-body">
          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Our Commitment to Your Satisfaction
            </h2>
            <p>
              At CarbonCraft, we take pride in the quality of our premium metal
              cards. We understand that making a purchase decision is important,
              which is why we offer a comprehensive refund and cancellation
              policy to ensure your complete satisfaction.
            </p>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              30-Day Money-Back Guarantee
            </h2>
            <p>
              We offer a 30-day money-back guarantee on all our products. If you
              are not completely satisfied with your purchase, you may return it
              within 30 days of delivery for a full refund, subject to the
              conditions outlined below.
            </p>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Cancellation Policy
            </h2>
            <p>
              You may cancel your order at any time before it has been shipped.
              Once an order has been shipped, it cannot be cancelled. To cancel
              an order, please contact us immediately at{" "}
              <a
                href="mailto:support@carboncraft.in"
                className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
              >
                support@carboncraft.in
              </a>{" "}
              with your order number.
            </p>
            <ul className="list-disc pl-6 mt-4 space-y-2">
              <li>
                <strong className="text-white">Before Production:</strong> Full
                refund will be processed within 5-7 business days.
              </li>
              <li>
                <strong className="text-white">During Production:</strong> 50%
                refund as custom engraving work may have begun.
              </li>
              <li>
                <strong className="text-white">After Shipping:</strong> Order
                cannot be cancelled; please initiate a return instead.
              </li>
            </ul>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Return Process
            </h2>
            <p>To initiate a return, please follow these steps:</p>
            <ol className="list-decimal pl-6 mt-4 space-y-2">
              <li>
                Contact our support team at{" "}
                <a
                  href="mailto:support@carboncraft.in"
                  className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
                >
                  support@carboncraft.in
                </a>{" "}
                within 30 days of receiving your order.
              </li>
              <li>
                Provide your order number and reason for return.
              </li>
              <li>
                Our team will provide you with return shipping instructions.
              </li>
              <li>
                Pack the product securely in its original packaging.
              </li>
              <li>
                Ship the product back to us using a trackable shipping method.
              </li>
            </ol>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Conditions for Return
            </h2>
            <ul className="list-disc pl-6 space-y-2">
              <li>
                The product must be in its original condition, unused and
                undamaged.
              </li>
              <li>
                The product must be returned in its original packaging with all
                accessories.
              </li>
              <li>
                Customized/engraved products may be subject to a restocking fee
                of up to 20%.
              </li>
              <li>
                Products damaged due to misuse, negligence, or unauthorized
                modifications are not eligible for return.
              </li>
            </ul>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Refund Processing
            </h2>
            <p>
              Once we receive your returned product and verify its condition,
              your refund will be processed within 5-7 business days. The refund
              will be credited to your original payment method.
            </p>
            <ul className="list-disc pl-6 mt-4 space-y-2">
              <li>
                <strong className="text-white">Credit/Debit Cards:</strong>{" "}
                Refunds typically appear within 5-10 business days.
              </li>
              <li>
                <strong className="text-white">UPI/Net Banking:</strong> Refunds
                are processed within 3-5 business days.
              </li>
              <li>
                <strong className="text-white">Wallets:</strong> Refunds are
                instant once processed.
              </li>
            </ul>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Damaged or Defective Products
            </h2>
            <p>
              If you receive a damaged or defective product, please contact us
              within 48 hours of delivery with photos of the damage. We will
              arrange for a replacement or full refund at no additional cost to
              you, including return shipping.
            </p>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Non-Returnable Items
            </h2>
            <p>The following items are not eligible for return or refund:</p>
            <ul className="list-disc pl-6 mt-4 space-y-2">
              <li>Products returned after 30 days of delivery.</li>
              <li>Products that have been used or show signs of wear.</li>
              <li>Products without original packaging or accessories.</li>
              <li>
                Gift cards and promotional items.
              </li>
            </ul>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Shipping Costs
            </h2>
            <p>
              Return shipping costs are the responsibility of the customer,
              unless the return is due to our error (damaged, defective, or
              wrong item shipped). We recommend using a trackable shipping
              service to ensure safe delivery.
            </p>
          </section>

          <section>
            <h2 className="text-xl font-heading font-semibold text-white mb-3">
              Contact Us
            </h2>
            <p>
              For any questions regarding our refund and cancellation policy,
              please contact us at:
            </p>
            <div className="mt-4 space-y-2">
              <p>
                <strong className="text-white">Email:</strong>{" "}
                <a
                  href="mailto:support@carboncraft.in"
                  className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
                >
                  support@carboncraft.in
                </a>
              </p>
              <p>
                <strong className="text-white">Phone:</strong>{" "}
                <a
                  href="tel:+918623882912"
                  className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
                >
                  +91 8623882912
                </a>
              </p>
            </div>
          </section>

          <p className="text-sm text-center mt-10 text-gray-500">
            Last Updated: Feb 25, 2025
          </p>
        </div>
      </div>
    </div>
  );
}
