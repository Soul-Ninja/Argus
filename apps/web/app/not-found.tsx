import Link from "next/link";
import { Bug } from "@/components/eyes";

export default function NotFound() {
  return (
    <main className="lost">
      <Bug name="loads" />
      <h1>Not one eye can see that page</h1>
      <p>The address may have a typing mistake.</p>
      <p><Link href="/">Go to your runs</Link></p>
    </main>
  );
}
