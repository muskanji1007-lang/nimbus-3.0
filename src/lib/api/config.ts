export const API_CONFIG = {
  baseUrl: (process.env.NEXT_PUBLIC_API_BASE_URL || "").replace(/\/+$/, ""),
  registerPath:
    process.env.NEXT_PUBLIC_API_REGISTER_PATH || "/api/v1/registrations",
  lookupPath:
    process.env.NEXT_PUBLIC_API_LOOKUP_PATH || "/api/v1/registrations/lookup",
  timeoutMs: 12_000,
} as const;

/**
 * Automatically runs in mock mode until NEXT_PUBLIC_API_BASE_URL is configured
 * (or if NEXT_PUBLIC_USE_MOCK_API is explicitly set to "true").
 */
export function isMockApiEnabled(): boolean {
  if (process.env.NEXT_PUBLIC_USE_MOCK_API === "true") return true;
  if (process.env.NEXT_PUBLIC_USE_MOCK_API === "false") {
    return API_CONFIG.baseUrl.length === 0;
  }
  return API_CONFIG.baseUrl.length === 0;
}
