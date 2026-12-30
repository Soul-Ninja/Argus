import type { components } from "./api-types";

type Schemas = components["schemas"];
export type Run = Schemas["RunView"];
export type RunListItem = Schemas["RunListItem"];
/** Streamed, so OpenAPI does not describe it. The API's EventView is the source. */
export type RunEvent = { run_id: string; sequence: number; kind: string; timestamp: string; payload: Record<string, unknown> };
export type Change = Schemas["Change"];
export type Artifact = Schemas["ArtifactView"];
export type RunRequest = Schemas["RunRequest"];
export type SiteRunRequest = Schemas["SiteRunRequest"];
export type RetestRequest = Schemas["RetestRequest"];
export type Origin = Schemas["OriginView"];
export type OriginRequest = Schemas["OriginRequest"];
export type VerifyRequest = Schemas["VerifyRequest"];
export type Demo = RunRequest["demo"];

export class ApiError extends Error {
  /** `status` is 0 when no answer arrived. */
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Reload the page and try again.";
}

export function isFinished(run: { status: string }): boolean {
  return run.status === "completed" || run.status === "failed";
}

/** A run's `demo` is a demo store's name or a website's origin. */
export function isSite(run: { demo: string }): boolean {
  return run.demo.startsWith("https://");
}

export function artifactUrl(runId: string, name: string): string {
  return `/v1/runs/${runId}/artifacts/${name.split("/").map(encodeURIComponent).join("/")}`;
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch {
    throw new ApiError(0, "Argus can't be reached. Check your connection and try again.");
  }
  if (response.ok) return response;
  const body: { detail?: unknown } | null = await response.json().catch(() => null);
  // Only the API answers with a detail. Anything else means the proxy could not reach it.
  if (typeof body?.detail === "string") throw new ApiError(response.status, body.detail);
  if (body?.detail) throw new ApiError(response.status, "Argus did not accept this request.");
  throw new ApiError(0, "The Argus API isn't answering. Check that it is running and try again.");
}

let session: Promise<unknown> | undefined;

/** Call the API, starting this browser's private session first if needed. */
export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const start = () =>
    (session ??= request("/v1/session", { method: "POST" }).catch((error) => {
      session = undefined;
      throw error;
    }));
  await start();
  let response: Response;
  try {
    response = await request(path, init);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    session = undefined; // It expired while the page was open
    await start();
    response = await request(path, init);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export function post<T>(path: string, body?: object): Promise<T> {
  return call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
}
