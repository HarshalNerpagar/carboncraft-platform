import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description:
    "CarbonCraft Privacy Policy - Learn how we collect, use, and protect your personal information in compliance with CCPA, CPRA, and other applicable data privacy laws.",
  alternates: {
    canonical: "/privacy-policy",
  },
};

export default function PrivacyPolicyPage() {
  return (
    <div className="min-h-screen bg-black py-12">
      <div className="p-6 max-w-3xl mx-auto text-gray-300 font-body">
        <h1 className="text-4xl font-display font-bold text-center mb-4 text-white">
          Privacy Policy
        </h1>
        <h2 className="text-xl font-heading font-semibold mb-2 text-white">
          CarbonCraft Privacy Policy
        </h2>
        <p className="text-sm text-gray-500 mb-6">Last Updated: Feb 25, 2025</p>

        <p>
          Welcome to{" "}
          <strong className="text-[#DDBE64]">www.carboncraft.in</strong>{" "}
          (&quot;Site&quot;). This Privacy Policy outlines how we collect, use,
          and protect your personal information, in compliance with the
          California Consumer Privacy Act (CCPA), the California Privacy Rights
          Act (CPRA), and other applicable data privacy laws.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Security of Your Information
        </h3>
        <p>
          Your personally identifiable information is kept secure. Only
          authorized employees, agents, and contractors who have agreed to keep
          information secure and confidential have access to this information.
          All emails and newsletters from this site allow you to opt out of
          further mailings.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Personal Information We Collect
        </h3>
        <p>
          When you visit the Site, we automatically collect certain information
          about your device and your interaction with the Site, including
          information about your web browser, IP address, time zone, and some of
          the cookies installed on your device (&quot;Device Information&quot;).
          We also collect information like your name, billing address, and
          shipping address when you make a purchase (&quot;Order
          Information&quot;).
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Technologies Used
        </h3>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            <strong>Cookies:</strong> Data files placed on your device, often
            including an anonymous unique identifier.
          </li>
          <li>
            <strong>Log files:</strong> Track actions on the Site and collect
            data such as your IP address, browser type, Internet service
            provider, and date/time stamps.
          </li>
        </ul>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          How We Use Your Personal Information
        </h3>
        <ul className="list-disc pl-6 space-y-2">
          <li>
            Fulfill orders, process payments, arrange shipping, and provide
            invoices/order confirmations.
          </li>
          <li>Communicate with you about your orders.</li>
          <li>Screen orders for risk or fraud.</li>
          <li>
            Provide information or advertising in line with your preferences.
          </li>
        </ul>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Cookies and Tracking Technologies
        </h3>
        <p>
          We use cookies and other tracking technologies to ensure essential
          website functions, analyze user behavior for website improvements, and
          serve personalized ads in compliance with privacy laws.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Do Not Track & Opt-Out Rights
        </h3>
        <p>
          Our Site does not respond to Do Not Track signals, but we provide
          options to manage your data collection preferences. Under the CCPA,
          you have the right to:
        </p>
        <ul className="list-disc pl-6 space-y-2 mt-2">
          <li>Opt out of the sale or sharing of your personal information.</li>
          <li>
            Limit the use of sensitive personal information, where applicable.
          </li>
          <li>
            Request access, correction, or deletion of the personal information
            we hold about you.
          </li>
        </ul>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Data Retention
        </h3>
        <p>
          We maintain your order information in our records unless and until you
          ask us to delete this information, in accordance with data retention
          regulations under CCPA/CPRA.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Children&apos;s Privacy
        </h3>
        <p>
          Our Site is not intended for individuals under the age of 18. We do
          not knowingly collect personal information from children. If we become
          aware that we have inadvertently collected such information, we will
          delete it.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Changes to This Policy
        </h3>
        <p>
          We may update this policy to reflect changes in our practices,
          compliance obligations, or operational needs. Updates will be posted
          on this page, and the &quot;Last Updated&quot; date will be revised
          accordingly. Please review it regularly.
        </p>

        <h3 className="text-xl font-heading font-semibold mt-6 text-white">
          Contact Us
        </h3>
        <p>
          For questions about this Privacy Policy or to exercise your rights,
          contact us at:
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
              href="tel:+918421373429"
              className="text-[#DDBE64] hover:text-yellow-400 transition-colors"
            >
              +91 8421373429
            </a>
          </p>
          <p>
            <strong className="text-white">Address:</strong> Flat No. 203, 2nd
            floor, Geeta Gokulam Apt, Block No. 502, near Jatra Hotel, Vrindavan
            Nagar, Nashik, Maharashtra 422006
          </p>
        </div>
      </div>
    </div>
  );
}
