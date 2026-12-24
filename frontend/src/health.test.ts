import { afterEach, expect, it, vi } from "vitest";
import { checkHealth } from "./health";

afterEach(() => {
  vi.unstubAllGlobals();
});

it.each([
  [200, true, "connected", "connected"],
  [503, false, "unavailable", "unavailable"],
  [200, false, "connected", "offline"],
  [500, true, "connected", "offline"],
] as const)("проверяет ответ %s, ok=%s", async (status, ok, db, expected) => {
  vi.stubGlobal("fetch", async () =>
    Response.json({ ok, db: { status: db } }, { status }),
  );
  expect(await checkHealth()).toBe(expected);
});

it("обрабатывает сетевой сбой", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
  expect(await checkHealth()).toBe("offline");
});

it("не принимает страницу HTML за ответ API", async () => {
  vi.stubGlobal("fetch", async () => new Response("<html></html>"));
  expect(await checkHealth()).toBe("offline");
});
