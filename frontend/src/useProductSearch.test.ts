import { effectScope } from "vue";
import { afterEach, expect, it, vi } from "vitest";
import { useProductSearch } from "./useProductSearch";

const item = {
  id: "42",
  revision: 1,
  original_name: "Yogurt",
  name_ru: "Йогурт",
  brand: null,
  per_100g: { kcal: "61", protein: "3.47", fat: "3.25", carbs: "4.66" },
};

function setup() {
  vi.useFakeTimers();
  const fetch = vi.fn<typeof globalThis.fetch>();
  vi.stubGlobal("fetch", fetch);
  const scope = effectScope();
  const search = scope.run(useProductSearch)!;
  return { ...search, fetch, scope };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("отправляет только последнее название и корректно кодирует запрос", async () => {
  const { query, state, fetch } = setup();
  fetch.mockResolvedValue(Response.json({ items: [item] }));
  query.value = "йо";
  await vi.advanceTimersByTimeAsync(200);
  query.value = "  йогрт & молоко  ";
  await vi.advanceTimersByTimeAsync(249);
  expect(fetch).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);
  expect(fetch).toHaveBeenCalledTimes(1);
  const url = new URL(String(fetch.mock.calls[0]?.[0]), "https://example.org");
  expect(url.pathname).toBe("/api/v1/products");
  expect(url.searchParams.get("q")).toBe("йогрт & молоко");
  expect(url.searchParams.get("limit")).toBe("10");
  expect(state.value).toEqual({ status: "ready", items: [item] });
});

it("игнорирует запоздалый результат и отменяет запрос при выходе", async () => {
  const { query, state, fetch, scope } = setup();
  let resolveFirst!: (response: Response) => void;
  const first = new Promise<Response>((resolve) => {
    resolveFirst = resolve;
  });
  fetch
    .mockReturnValueOnce(first)
    .mockResolvedValueOnce(Response.json({ items: [] }));
  query.value = "йогурт";
  await vi.advanceTimersByTimeAsync(250);
  query.value = "борщ";
  expect(fetch.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
  await vi.advanceTimersByTimeAsync(250);
  resolveFirst(Response.json({ items: [item] }));
  await vi.advanceTimersByTimeAsync(0);
  expect(state.value).toEqual({ status: "ready", items: [] });
  scope.stop();
  expect(fetch.mock.calls[1]?.[1]?.signal?.aborted).toBe(true);
});

it("при очистке поля убирает результаты и отменяет таймер", async () => {
  const { query, state, fetch } = setup();
  query.value = "яблоко";
  query.value = "   ";
  await vi.advanceTimersByTimeAsync(500);
  expect(fetch).not.toHaveBeenCalled();
  expect(state.value.status).toBe("idle");
});

it.each(["%%%", "а".repeat(121)])("отклоняет некорректный ввод", async (q) => {
  const { query, state, fetch } = setup();
  query.value = q;
  await vi.advanceTimersByTimeAsync(250);
  expect(state.value.status).toBe("invalid");
  expect(fetch).not.toHaveBeenCalled();
});

it.each([
  [422, {}, "invalid"],
  [503, {}, "error"],
  [200, { items: [{ ...item, per_100g: null }] }, "error"],
  [200, { items: [] }, "ready"],
] as const)(
  "различает пустую выдачу и ошибку %s",
  async (status, body, expected) => {
    const { query, state, fetch, search } = setup();
    fetch.mockResolvedValue(Response.json(body, { status }));
    query.value = "суп";
    search();
    await vi.advanceTimersByTimeAsync(0);
    expect(state.value.status).toBe(expected);
  },
);

it("повторяет запрос после сетевого сбоя", async () => {
  const { query, state, fetch, search } = setup();
  fetch
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(Response.json({ items: [item] }));
  query.value = "йогурт";
  await vi.advanceTimersByTimeAsync(250);
  expect(state.value.status).toBe("error");
  search();
  await vi.advanceTimersByTimeAsync(0);
  expect(state.value.status).toBe("ready");
});
