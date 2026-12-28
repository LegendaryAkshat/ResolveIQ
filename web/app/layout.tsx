import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "./style.css";
import "./operations.css";
import "./investigation.css";
import "./communication.css";
import "./session.css";
import "./walkthrough.css";
import "./review.css";

export const metadata: Metadata = {
  title: "ResolveIQ · After-sales workspace",
  description:
    "Investigate furniture claims and review component replacements.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
