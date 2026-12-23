// NEXT_PUBLIC_DEMO=1 builds the static demo for GitHub Pages: no server, served from a sub-path.
const demo = process.env.NEXT_PUBLIC_DEMO === "1";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  devIndicators: false,
  agentRules: false,
  experimental: { agentUpgrade: false },
  ...(demo && { output: "export", trailingSlash: true, basePath: process.env.NEXT_PUBLIC_BASE_PATH || "" }),
};
export default nextConfig;
