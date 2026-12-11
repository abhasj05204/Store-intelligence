import type { NextConfig } from "next";

const origin = new URL(process.env.CENTRAL_API_ORIGIN ?? "http://127.0.0.1:8001");
const local = ["127.0.0.1", "localhost", "[::1]"].includes(origin.hostname);
if (
  (origin.protocol !== "https:" && !(local && origin.protocol === "http:")) ||
  origin.username || origin.password || origin.pathname !== "/" || origin.search || origin.hash
) {
  throw new Error("CENTRAL_API_ORIGIN must be an HTTPS or local HTTP origin");
}
const config: NextConfig = {
  poweredByHeader: false,
  async rewrites() {
    return [{
      source: "/backend/api/v1/:path*",
      destination: origin.origin + "/api/v1/:path*",
    }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
      ],
    }];
  },
};
export default config;
