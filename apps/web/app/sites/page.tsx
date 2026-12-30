import type { Metadata } from "next";
import { Sites } from "@/components/sites";

export const metadata: Metadata = { title: "Your websites" };

export default function SitesPage() {
  return (
    <main>
      <h1>Your websites</h1>
      <p>Prove that a website is yours. Argus can only test its demo stores for now, so verifying a site does not start a test.</p>
      <p className="note">Only this browser can see the websites you add, for up to seven days.</p>
      <Sites />
    </main>
  );
}
