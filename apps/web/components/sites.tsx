"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import { call, post, type Origin, type OriginRequest } from "@/lib/api";
import { Problem } from "./problem";
import { Site } from "./site";

export function Sites() {
  const [sites, setSites] = useState<Origin[]>();
  const [loadError, setLoadError] = useState<unknown>();
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    let stopped = false;
    call<Origin[]>("/v1/origins").then(
      (found) => !stopped && setSites(found),
      (problem) => !stopped && setLoadError(problem),
    );
    return () => {
      stopped = true;
    };
  }, []);

  function keep(site: Origin) {
    setSites((all = []) => (all.some((s) => s.id === site.id) ? all.map((s) => (s.id === site.id ? site : s)) : [site, ...all]));
  }

  async function add(event: React.SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      keep(await post<Origin>("/v1/origins", { address } satisfies OriginRequest));
      setAddress("");
    } catch (problem) {
      setError(problem);
    }
    setBusy(false);
  }

  return (
    <>
      <form className="add-site" onSubmit={add}>
        <label className="field">
          Website address
          <input
            type="text" inputMode="url" autoComplete="url" autoCapitalize="none" spellCheck={false} required maxLength={500}
            placeholder="https://shop.example.com" value={address} onChange={(e) => setAddress(e.target.value)}
          />
        </label>
        <button className="primary" disabled={busy}>{busy ? "Adding…" : "Add website"}</button>
        <Problem error={error} />
      </form>
      <section>
        <h2>Added websites</h2>
        <Problem error={loadError} />
        {!sites && !loadError && <div className="skeleton" aria-label="Loading websites" role="status" />}
        {sites?.length === 0 && (
          <div className="nothing">
            <Image src="/cow.svg" width={186} height={140} alt="" unoptimized />
            <p>None yet. Add one to see how to prove it&apos;s yours.</p>
          </div>
        )}
        {sites && sites.length > 0 && (
          <ul className="sites">
            {sites.map((site) => (
              <Site key={site.id} site={site} onChange={keep} onRemoved={() => setSites((all) => all?.filter((s) => s.id !== site.id))} />
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
