"use client";

import { useEffect, useRef, useState } from "react";
import Script from "next/script";

interface TrustpilotWidgetProps {
  businessUnitId?: string;
  templateId?: string;
  locale?: string;
  styleHeight?: string;
  styleWidth?: string;
  token?: string;
}

export default function TrustpilotWidget({
  businessUnitId = "68a2be4c576f64d91294beca",
  templateId = "56278e9abfbbba0bdcd568bc",
  locale = "en-US",
  styleHeight = "52px",
  styleWidth = "100%",
  token = "d229557f-f124-4d89-ab14-153f4a056f1a",
}: TrustpilotWidgetProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [isVisible, setIsVisible] = useState(false);
  const [scriptLoaded, setScriptLoaded] = useState(false);

  // Use IntersectionObserver to detect when widget scrolls into view
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setIsVisible(true);
            observer.disconnect();
          }
        });
      },
      {
        rootMargin: "100px", // Preload 100px before visible
        threshold: 0,
      }
    );

    if (containerRef.current) {
      observer.observe(containerRef.current);
    }

    return () => observer.disconnect();
  }, []);

  // Initialize Trustpilot widget after script loads
  useEffect(() => {
    if (scriptLoaded && isVisible && containerRef.current) {
      // Trustpilot's widget bootstrap code
      const trustpilotWidget = (window as Window & { Trustpilot?: { loadFromElement: (el: HTMLElement, rebind?: boolean) => void } }).Trustpilot;
      if (trustpilotWidget) {
        const widgetElement = containerRef.current.querySelector(".trustpilot-widget");
        if (widgetElement) {
          trustpilotWidget.loadFromElement(widgetElement as HTMLElement, true);
        }
      }
    }
  }, [scriptLoaded, isVisible]);

  return (
    <div ref={containerRef} className="flex flex-col items-center">
      {/* Only load Trustpilot script when visible */}
      {isVisible && (
        <Script
          src="//widget.trustpilot.com/bootstrap/v5/tp.widget.bootstrap.min.js"
          strategy="lazyOnload"
          onLoad={() => setScriptLoaded(true)}
        />
      )}

      {/* Widget placeholder/actual widget */}
      <div
        className="trustpilot-widget max-w-md w-full mb-2"
        data-locale={locale}
        data-template-id={templateId}
        data-businessunit-id={businessUnitId}
        data-style-height={styleHeight}
        data-style-width={styleWidth}
        data-token={token}
      >
        <a
          href="https://www.trustpilot.com/review/neozap.carboncraft.in"
          target="_blank"
          rel="noopener noreferrer"
          className="text-[#20c8a4] hover:text-[#20c8a4] font-ui font-semibold transition-colors duration-200"
        >
          Trustpilot Reviews
        </a>
      </div>
    </div>
  );
}
