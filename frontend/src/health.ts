export type Health = "connected" | "unavailable" | "offline";

export async function checkHealth(): Promise<Health> {
  try {
    const response = await fetch("/api/health", {
      cache: "no-store",
      signal: AbortSignal.timeout(6000),
    });
    const data: unknown = await response.json();
    if (typeof data !== "object" || !data || !("ok" in data) || !("db" in data))
      return "offline";
    const db = data.db;
    if (typeof db !== "object" || !db || !("status" in db)) return "offline";
    if (
      response.status === 200 &&
      data.ok === true &&
      db.status === "connected"
    )
      return "connected";
    if (
      response.status === 503 &&
      data.ok === false &&
      db.status === "unavailable"
    )
      return "unavailable";
    return "offline";
  } catch (error) {
    if (
      error instanceof TypeError ||
      error instanceof SyntaxError ||
      error instanceof DOMException
    )
      return "offline";
    throw error;
  }
}
