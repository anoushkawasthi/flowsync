import { brand } from "@buildberry/contracts";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./style.css";
import "./controls.css";
import "./clash.css";

export const metadata: Metadata = { title: brand.site.name };

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#17101b" },
  ],
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
