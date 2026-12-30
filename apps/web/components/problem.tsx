import { messageOf } from "@/lib/api";

export function Problem({ error }: { error: unknown }) {
  return error ? <p className="problem" role="alert">{messageOf(error)}</p> : null;
}
