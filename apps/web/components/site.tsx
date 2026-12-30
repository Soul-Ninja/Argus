"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { call, post, type Origin, type OriginRequest, type Run, type SiteRunRequest, type VerifyRequest } from "@/lib/api";
import { when } from "@/lib/text";
import { Problem } from "./problem";

type Method = VerifyRequest["method"];
const METHODS: Record<Method, string> = { meta: "Meta tag", dns: "DNS record", file: "File" };

export function Site({ site, onChange, onRemoved }: { site: Origin; onChange: (site: Origin) => void; onRemoved: () => void }) {
  const [method, setMethod] = useState<Method>("meta");
  const [busy, setBusy] = useState<"check" | "renew" | "remove">();
  const [error, setError] = useState<unknown>();
  const name = site.origin.replace("https://", "");

  async function run(what: "check" | "renew" | "remove", action: () => Promise<void>) {
    setBusy(what);
    setError(undefined);
    try {
      await action();
    } catch (problem) {
      setError(problem);
    }
    setBusy(undefined);
  }

  const check = () => run("check", async () => onChange(await post<Origin>(`/v1/origins/${site.id}/verify`, { method } satisfies VerifyRequest)));
  const renew = () => run("renew", async () => onChange(await post<Origin>("/v1/origins", { address: site.origin } satisfies OriginRequest)));
  const remove = () => run("remove", async () => {
    await call(`/v1/origins/${site.id}`, { method: "DELETE" });
    onRemoved();
  });

  return (
    <li>
      <div className="site-head">
        <div>
          <h3>{name}</h3>
          <small role="status">
            {site.status === "verified" && site.method && `Verified by ${METHODS[site.method].replace(/^[MF]/, (c) => c.toLowerCase())}, ${when(site.verified_at!)}`}
            {site.status === "pending" && `Not verified yet. These instructions work until ${when(site.expires_at)}`}
            {site.status === "expired" && "Not verified. The instructions have expired"}
          </small>
        </div>
        <button onClick={remove} disabled={!!busy} aria-label={`Remove ${name}`}>{busy === "remove" ? "Removing…" : "Remove"}</button>
      </div>
      {site.proof && (
        <div className="proof">
          <fieldset>
            <legend>How to prove it&apos;s yours</legend>
            <div className="methods">
              {(Object.keys(METHODS) as Method[]).map((option) => (
                <label key={option}>
                  <input type="radio" name={`method-${site.id}`} checked={method === option} onChange={() => { setMethod(option); setError(undefined); }} />
                  {METHODS[option]}
                </label>
              ))}
            </div>
          </fieldset>
          {method === "meta" && <Copy label="Add this inside the head of your home page" text={site.proof.meta_tag} />}
          {method === "dns" && (
            <>
              <Copy label="Add a TXT record with this name" text={site.proof.dns_name} />
              <Copy label="Give it this value" text={site.proof.dns_value} />
            </>
          )}
          {method === "file" && (
            <>
              <Copy label="Publish a text file at this address" text={site.proof.file_url} />
              <Copy label="Put only this in it" text={site.proof.file_content} />
            </>
          )}
          <Problem error={error} />
          <button className="primary" onClick={check} disabled={!!busy}>{busy === "check" ? "Checking…" : "Check now"}</button>
        </div>
      )}
      {site.status === "verified" && <TestSite site={site} />}
      {site.status === "expired" && <button onClick={renew} disabled={!!busy}>{busy === "renew" ? "Getting…" : "Get new instructions"}</button>}
      {!site.proof && <Problem error={error} />}
    </li>
  );
}

function TestSite({ site }: { site: Origin }) {
  const router = useRouter();
  const [hosts, setHosts] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function start(event: React.SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const body = { page_targets: 50, asset_hosts: hosts.split(/[\s,]+/).filter(Boolean) } satisfies SiteRunRequest;
      router.push(`/runs/${(await post<Run>(`/v1/origins/${site.id}/runs`, body)).id}`);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <form className="proof" onSubmit={start}>
      <label className="field">
        Other hosts it loads files from (optional)
        <input type="text" autoCapitalize="none" spellCheck={false} placeholder="cdn.example.com, fonts.gstatic.com" value={hosts} onChange={(e) => setHosts(e.target.value)} />
        <small>Files from any other host are blocked. If a result says one was refused, add its host here.</small>
      </label>
      <Problem error={error} />
      <button className="primary" disabled={busy}>{busy ? "Starting…" : "Test this website"}</button>
    </form>
  );
}

function Copy({ label, text }: { label: string; text: string }) {
  const [said, setSaid] = useState("Copy");

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setSaid("Copied");
    } catch {
      setSaid("Can't copy");
    }
    setTimeout(() => setSaid("Copy"), 2000);
  }

  return (
    <div className="copy">
      <span>{label}</span>
      <code>{text}</code>
      <button onClick={copy} aria-label={said === "Copy" ? `Copy: ${label}` : said}>{said}</button>
    </div>
  );
}
