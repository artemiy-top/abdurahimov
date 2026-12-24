export function request(
  path: string,
  method: "GET" | "POST" | "PATCH" | "DELETE" = "GET",
  body?: object,
  signal?: AbortSignal,
) {
  const timeout = AbortSignal.timeout(10000);
  const headers = new Headers();
  if (method !== "GET") headers.set("X-Protein-Request", "1");
  if (body) headers.set("Content-Type", "application/json");
  return fetch("/api/v1/" + path, {
    method,
    headers,
    body: JSON.stringify(body),
    cache: "no-store",
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
}
