import { RunHistory } from "@/components/run-history";
import { StartRun } from "@/components/start-run";

export default function Home() {
  return (
    <main className="home">
      <section>
        <h1>Test a demo store</h1>
        <p>Argus opens the store in a real browser, tries what a shopper would do and shows what broke.</p>
        <StartRun />
      </section>
      <section>
        <h2>Your runs</h2>
        <RunHistory />
      </section>
    </main>
  );
}
