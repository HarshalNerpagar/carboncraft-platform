import { MetadataRoute } from "next";

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "https://neozap.carboncraft.in";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      // General crawlers
      {
        userAgent: "*",
        allow: "/",
        disallow: ["/api/", "/order/", "/order-confirmation", "/_next/", "/private/"],
      },
      // AI Crawlers - explicitly allow for AI search engines
      {
        userAgent: "GPTBot",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "ChatGPT-User",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "PerplexityBot",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "ClaudeBot",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "Anthropic-AI",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "Google-Extended",
        allow: ["/", "/products", "/product/", "/faq", "/contact", "/security", "/llms.txt"],
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "Googlebot",
        allow: "/",
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
      {
        userAgent: "Bingbot",
        allow: "/",
        disallow: ["/api/", "/order/", "/order-confirmation"],
      },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
