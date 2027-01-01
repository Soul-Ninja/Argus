import type { Metadata } from "next";
import Link from "next/link";
import { Eye } from "@/components/eyes";
import localFont from "next/font/local";
import "./globals.css";

const gasoek = localFont({ src: "./fonts/gasoek.woff2", variable: "--gasoek" });
const gabarito = localFont({ src: "./fonts/gabarito.woff2", variable: "--gabarito", weight: "400 900" });

export const metadata: Metadata = {
  title: { default: "Argus", template: "%s · Argus" },
  description: "Tests a website in a real browser and shows the evidence.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${gasoek.variable} ${gabarito.variable}`}>
      <body>
        <nav aria-label="Main">
          <Link href="/" className="name"><Eye />Argus</Link>
          <Link href="/sites">Your websites</Link>
        </nav>
        {children}
      </body>
    </html>
  );
}
