import type { Metadata } from "next";
import { RunScreen } from "@/components/run-screen";

export const metadata: Metadata = { title: "Test run" };

export default async function RunPage({ params }: PageProps<"/runs/[id]">) {
  const { id } = await params;
  return <RunScreen key={id} id={id} />;
}
