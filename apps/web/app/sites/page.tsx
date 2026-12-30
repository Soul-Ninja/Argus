import type { Metadata } from "next";
import { Sites } from "@/components/sites";

export const metadata: Metadata = { title: "Your websites" };

export default function SitesPage() {
  return (
    <main>
      <h1>Your websites</h1>
      <p>Prove that a website is yours, then test it. Argus opens pages and closed menus, and never submits forms.</p>
      <p className="note">Only this browser can see the websites you add, for up to seven days.</p>
      <Sites />
    </main>
  );
}
