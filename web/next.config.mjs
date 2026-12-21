const development = process.env.NODE_ENV === "development";

/** @type {import('next').NextConfig} */
const config = {
  devIndicators: false,
  images: { unoptimized: true },
  ...(development
    ? {
        rewrites: async () => [
          {
            source: "/api/:path*",
            destination: "http://127.0.0.1:8099/api/:path*",
          },
        ],
      }
    : { output: "export" }),
};

export default config;
