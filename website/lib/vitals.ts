import { onCLS, onINP, onLCP, onFCP, onTTFB, Metric } from "web-vitals";

/**
 * Core Web Vitals Monitoring
 *
 * Captures and reports Core Web Vitals metrics:
 * - LCP (Largest Contentful Paint) - Loading performance
 * - CLS (Cumulative Layout Shift) - Visual stability
 * - INP (Interaction to Next Paint) - Interactivity
 * - FCP (First Contentful Paint) - Initial render
 * - TTFB (Time to First Byte) - Server response time
 */

// Threshold values for Core Web Vitals (in ms or unitless for CLS)
const THRESHOLDS = {
  LCP: { good: 2500, needsImprovement: 4000 },
  CLS: { good: 0.1, needsImprovement: 0.25 },
  INP: { good: 200, needsImprovement: 500 },
  FCP: { good: 1800, needsImprovement: 3000 },
  TTFB: { good: 800, needsImprovement: 1800 },
};

// Get rating based on metric value
function getRating(name: string, value: number): "good" | "needs-improvement" | "poor" {
  const threshold = THRESHOLDS[name as keyof typeof THRESHOLDS];
  if (!threshold) return "good";

  if (value <= threshold.good) return "good";
  if (value <= threshold.needsImprovement) return "needs-improvement";
  return "poor";
}

// Format metric for logging
function formatMetric(metric: Metric): string {
  const rating = getRating(metric.name, metric.value);
  const ratingEmoji = rating === "good" ? "✅" : rating === "needs-improvement" ? "⚠️" : "❌";
  const unit = metric.name === "CLS" ? "" : "ms";

  return `${ratingEmoji} ${metric.name}: ${metric.value.toFixed(2)}${unit} (${rating})`;
}

// Send metric to Google Analytics 4
function sendToGA4(metric: Metric) {
  // Check if gtag is available
  if (typeof window === "undefined" || !window.gtag) {
    return;
  }

  const rating = getRating(metric.name, metric.value);

  // Send as GA4 custom event
  window.gtag("event", "web_vitals", {
    event_category: "Web Vitals",
    event_label: metric.name,
    value: Math.round(metric.name === "CLS" ? metric.value * 1000 : metric.value),
    metric_id: metric.id,
    metric_value: metric.value,
    metric_rating: rating,
    metric_delta: metric.delta,
    navigation_type: metric.navigationType,
    non_interaction: true,
  });
}

// Log metric to console in development
function logToConsole(metric: Metric) {
  if (process.env.NODE_ENV !== "development") {
    return;
  }

  console.log(
    `%c[Web Vitals] ${formatMetric(metric)}`,
    metric.name === "CLS"
      ? "color: #9c27b0"
      : metric.name === "LCP"
      ? "color: #2196f3"
      : metric.name === "INP"
      ? "color: #4caf50"
      : metric.name === "FCP"
      ? "color: #ff9800"
      : "color: #795548"
  );
}

// Report handler that sends to all destinations
function reportHandler(metric: Metric) {
  // Log to console in development
  logToConsole(metric);

  // Send to GA4 in production
  if (process.env.NODE_ENV === "production") {
    sendToGA4(metric);
  }
}

/**
 * Initialize Core Web Vitals monitoring
 * Call this once in your app's root component or layout
 */
export function initWebVitals() {
  if (typeof window === "undefined") {
    return;
  }

  try {
    onCLS(reportHandler);
    onINP(reportHandler);
    onLCP(reportHandler);
    onFCP(reportHandler);
    onTTFB(reportHandler);

    if (process.env.NODE_ENV === "development") {
      console.log("%c[Web Vitals] Monitoring initialized", "color: #4caf50; font-weight: bold");
    }
  } catch (error) {
    console.error("[Web Vitals] Failed to initialize:", error);
  }
}

/**
 * Get current performance metrics snapshot
 * Useful for debugging and manual checks
 */
export function getPerformanceSnapshot() {
  if (typeof window === "undefined" || !window.performance) {
    return null;
  }

  const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming;
  const paint = performance.getEntriesByType("paint");

  const fcp = paint.find((entry) => entry.name === "first-contentful-paint");

  return {
    ttfb: navigation?.responseStart - navigation?.requestStart || 0,
    fcp: fcp?.startTime || 0,
    domContentLoaded: navigation?.domContentLoadedEventEnd - navigation?.fetchStart || 0,
    load: navigation?.loadEventEnd - navigation?.fetchStart || 0,
    transferSize: navigation?.transferSize || 0,
  };
}

// Note: gtag type is declared in lib/gtag.ts
