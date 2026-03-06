import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";

const API_BASE_URL = process.env.API_BASE_URL;
const LARAVEL_API_KEY = process.env.LARAVEL_API_KEY || process.env.WEBSITE_API_KEY || "";

export async function POST(request: NextRequest) {
  // Rate limiting: 3 requests per minute (stricter for file uploads)
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.upload, 3, ip);
  if (!allowed) return response;

  // Validate config
  if (!API_BASE_URL || !LARAVEL_API_KEY) {
    console.error("CRITICAL: API_BASE_URL or API key not configured");
    return NextResponse.json(
      { error: "Server configuration error", success: false },
      { status: 500 }
    );
  }

  try {
    const formData = await request.formData();

    // Forward FormData to backend
    const response = await fetch(`${API_BASE_URL}/files/upload`, {
      method: "POST",
      headers: {
        "X-API-Key": LARAVEL_API_KEY,
      },
      body: formData,
    });

    if (!response.ok) {
      const errorText = await response.text();
      console.error("File upload error:", errorText);
      return NextResponse.json(
        { error: "Failed to upload files", success: false },
        { status: response.status }
      );
    }

    const data = await response.json();

    return NextResponse.json({
      success: true,
      files: data.files || [],
    });
  } catch (error) {
    console.error("File upload error:", error);
    return NextResponse.json(
      { error: "Internal server error", success: false },
      { status: 500 }
    );
  }
}
