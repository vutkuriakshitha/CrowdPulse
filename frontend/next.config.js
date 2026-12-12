/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Pages merged into others (Dec 2026): old links and bookmarks still land somewhere useful.
  async redirects() {
    return [
      { source: "/twin", destination: "/", permanent: false }, // same live map + zone details as Overview
      { source: "/cameras", destination: "/settings", permanent: false }, // cameras are listed and switched on/off in Settings
    ];
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"}/api/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
