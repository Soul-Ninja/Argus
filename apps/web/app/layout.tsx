import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Argus", template: "%s · Argus" },
  description: "Tests a website in a real browser and shows the evidence.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <nav aria-label="Main"><Link href="/">Argus</Link><Link href="/sites">Your websites</Link></nav>
        {children}
      </body>
    </html>
  );
}
