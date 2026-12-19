import type { NextConfig } from "next";

// Single-container deployments (e.g. Hugging Face Spaces) build with API_PROXY_URL set:
// the browser calls /api/* on the console's own origin and Next forwards it to the API.
const apiProxy = process.env.API_PROXY_URL;

const nextConfig: NextConfig = {
  output: "standalone",
  compress: !apiProxy, // compression would buffer the Server-Sent Events stream
  async rewrites() {
    return apiProxy ? [{ source: "/api/:path*", destination: `${apiProxy}/api/:path*` }] : [];
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
