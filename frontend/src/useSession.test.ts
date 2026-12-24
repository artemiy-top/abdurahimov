import { effectScope } from "vue";
import { afterEach, it, expect, vi } from "vitest";
import { useSession, validPassword } from "./useSession";

const guest = {
  mode: "guest",
  guest_count: 0,
  expires_at: "2027-01-31T12:00:00Z",
};
const account = { ...guest, mode: "account" };
const pending = { ...guest, mode: "pending", guest_count: 3 };
const mail = "example@example.org";
const input = "я".repeat(15);
function setup() {
  const scope = effectScope();
  const auth = scope.run(useSession)!;
  const fetch = vi.fn<typeof globalThis.fetch>();
  vi.stubGlobal("fetch", fetch);
  return { ...auth, fetch, scope };
}
afterEach(() => vi.unstubAllGlobals());

it("считает длину пароля в символах без обрезки", () => {
  expect(validPassword("", "login")).toBe(false);
  expect(validPassword("а", "login")).toBe(true);
  expect(validPassword("😀".repeat(14), "register")).toBe(false);
  expect(validPassword(input, "register")).toBe(true);
  expect(validPassword(" ".repeat(15), "register")).toBe(false);
  expect(validPassword(" ".repeat(14) + "я", "register")).toBe(true);
  expect(validPassword("😀".repeat(128), "register")).toBe(true);
  expect(validPassword("я".repeat(129), "login")).toBe(false);
});

it.each([account, pending, guest])(
  "различает смену сессии и продление гостя при том же режиме $mode",
  async (mode) => {
    const { fetch, open, revision, checkTab } = setup();
    fetch
      .mockResolvedValueOnce(Response.json(mode))
      .mockResolvedValueOnce(
        Response.json({ ...mode, expires_at: "2027-02-01T12:00:00Z" }),
      );
    await open();
    const before = revision.value;
    await checkTab();
    expect(revision.value).toBe(before + (mode.mode === "guest" ? 0 : 1));
  },
);

it("создаёт гостевую сессию, регистрирует без отдельного переноса, после выхода открывает новую сессию", async () => {
  const { session, busy, open, logout, authenticate, fetch } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(account, { status: 201 }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
    .mockResolvedValueOnce(Response.json(guest));
  await open();
  expect(session.value).toEqual(guest);
  await authenticate("register", mail, input);
  expect(session.value).toEqual(account);
  const result = logout();
  expect(session.value).toBeUndefined();
  expect(busy.value).toBe(true);
  await result;
  expect(session.value).toEqual(guest);
  expect(
    fetch.mock.calls.map(([url, options]) => [
      url,
      options?.method,
      new Headers(options?.headers).get("X-Protein-Request"),
    ]),
  ).toEqual([
    ["/api/v1/session", "POST", "1"],
    ["/api/v1/register", "POST", "1"],
    ["/api/v1/session", "DELETE", "1"],
    ["/api/v1/session", "POST", "1"],
  ]);
});

it("после входа ждёт выбора и при сбое повторяет только явное решение", async () => {
  const { session, error, open, authenticate, decide, fetch } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(pending))
    .mockRejectedValueOnce(new TypeError())
    .mockResolvedValueOnce(Response.json(account));
  await open();
  await authenticate("login", mail, input);
  expect(session.value).toEqual(pending);
  expect(fetch.mock.calls[1]?.[0]).toBe("/api/v1/login");
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body))).toEqual({
    email: mail,
    password: input,
  });
  await decide({ action: "transfer" });
  expect(error.value).not.toBe("");
  expect(session.value).toEqual(pending);
  await Promise.all([
    decide({ action: "transfer" }),
    decide({ action: "transfer" }),
  ]);
  expect(fetch).toHaveBeenCalledTimes(4);
  expect(fetch.mock.calls[3]?.[0]).toBe("/api/v1/guest-decision");
  expect(fetch.mock.calls[3]?.[1]?.body).toBe(
    JSON.stringify({ action: "transfer" }),
  );
  expect(session.value).toEqual(account);
});
it("восстанавливает ожидание после перезагрузки и отправляет подтверждённое удаление", async () => {
  const { fetch, open, session, decide } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(pending))
    .mockResolvedValueOnce(Response.json(account));
  await open();
  expect(session.value).toEqual(pending);
  expect(fetch).toHaveBeenCalledTimes(1);
  await decide({ action: "discard", confirmed: true });
  expect(fetch.mock.calls[1]?.[1]?.body).toBe(
    JSON.stringify({ action: "discard", confirmed: true }),
  );
  expect(session.value).toEqual(account);
});
it.each([
  [401, "invalid_credentials", "Неверная"],
  [409, "email_taken", "зарегистрирована"],
  [429, "too_many", "попыток"],
] as const)(
  "сохраняет гостевую сессию при %s %s",
  async (status, code, text) => {
    const { session, fetch, error, open, authenticate } = setup();
    fetch
      .mockResolvedValueOnce(Response.json(guest))
      .mockResolvedValueOnce(Response.json({ code }, { status }));
    await open();
    await authenticate(
      code === "email_taken" ? "register" : "login",
      mail,
      input,
    );
    expect(error.value).toContain(text);
    expect(session.value).toEqual(guest);
  },
);
it("после конфликта решения обновляет сессию, не повторяя действие", async () => {
  const { fetch, open, session, decide } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(pending))
    .mockResolvedValueOnce(
      Response.json({ code: "decision_conflict" }, { status: 409 }),
    )
    .mockResolvedValueOnce(Response.json(account));
  await open();
  await decide({ action: "transfer" });
  expect(fetch.mock.calls[2]?.[1]?.method).toBe("GET");
  expect(session.value).toEqual(account);
});
it("при возврате на вкладку обнаруживает изменение и истечение сессии", async () => {
  const { fetch, open, session, checkTab, revision } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(account))
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(
      Response.json({ code: "session_expired" }, { status: 401 }),
    );
  await open();
  const before = revision.value;
  await checkTab();
  expect(session.value).toEqual(guest);
  expect(revision.value).toBeGreaterThan(before);
  await checkTab();
  expect(session.value).toBeUndefined();
});
it("не показывает прошлый аккаунт при ошибке выхода", async () => {
  const { fetch, open, session, logout, logoutFailed } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(account))
    .mockRejectedValueOnce(new TypeError());
  await open();
  await logout();
  expect(logoutFailed.value).toBe(true);
  expect(session.value).toBeUndefined();
});
