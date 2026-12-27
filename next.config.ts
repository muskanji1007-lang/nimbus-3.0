import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  async rewrites() {
    return {
      beforeFiles: [
        {
          source: "/register",
          has: [{ type: "query", key: "embed", value: "1" }],
          destination: "/register/embed",
        },
      ],
    };
  },
  async headers() {
    return [
      {
        source: "/register/embed",
        headers: [
          {
            key: "Content-Security-Policy",
            value:
              "frame-ancestors 'self' https: http://localhost:* http://127.0.0.1:*",
          },
        ],
      },
    ];
  },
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
