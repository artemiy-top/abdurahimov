import { effectScope } from "vue";
import { it, afterEach, vi, expect } from "vitest";
import { localDate, useDiary, type Entry, type Serving } from "./useDiary";

const date = "2027-01-31";
const serving: Serving = { date, meal: "breakfast", grams: "150" };
const product = {
  id: "42",
  revision: 3,
  original_name: "Yogurt",
  brand: null,
  name_ru: "Йогурт",
  per_100g: { kcal: "100", protein: "5", fat: "4", carbs: "10" },
};
const entry: Entry = {
  ...serving,
  id: "51",
  version: 2,
  display_name: "Йогурт",
  per_100g: product.per_100g,
  portion: { kcal: "150", protein: "7.5", fat: "6", carbs: "15" },
};
const empty = {
  date,
  entries: [],
  total: { kcal: "0", protein: "0", fat: "0", carbs: "0" },
};
const filled = { date, entries: [entry], total: entry.portion };
const guest = { mode: "guest", guest_count: 0 };
function setup() {
  const scope = effectScope();
  const state = scope.run(useDiary)!;
  const fetch = vi.fn<typeof globalThis.fetch>();
  vi.stubGlobal("fetch", fetch);
  return { ...state, fetch, scope };
}
afterEach(() => vi.unstubAllGlobals());

it("открывает сессию перед чтением локальной даты и загружает пустой день", async () => {
  const { fetch, load, diary } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(empty));
  await load(localDate(new Date(2027, 0, 31, 0, 5)));
  expect(fetch.mock.calls[0]?.[0]).toBe("/api/v1/session");
  expect(fetch.mock.calls[0]?.[1]?.method).toBe("POST");
  expect(
    new Headers(fetch.mock.calls[0]?.[1]?.headers).get("X-Protein-Request"),
  ).toBe("1");
  expect(fetch.mock.calls[1]?.[0]).toBe("/api/v1/diary?date=" + date);
  expect(diary.value).toEqual(empty);
});

it("не дублирует POST, передаёт ревизию и обновляет итоги после каждого изменения", async () => {
  const { fetch, load, diary, change } = setup();
  const next = "2027-02-01";
  const move = { ...serving, date: next };
  const moved = { ...entry, date: next, version: 3 };
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(empty))
    .mockResolvedValueOnce(Response.json(entry, { status: 201 }))
    .mockResolvedValueOnce(Response.json(filled))
    .mockResolvedValueOnce(Response.json(moved))
    .mockResolvedValueOnce(
      Response.json({ ...filled, date: next, entries: [moved] }),
    )
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
    .mockResolvedValueOnce(Response.json({ ...empty, date: next }));
  await load(date);
  await Promise.all([change(product, serving), change(product, serving)]);
  expect(diary.value).toEqual(filled);
  await change(entry, move);
  expect(diary.value?.date).toBe(next);
  await change(moved);
  expect(diary.value?.entries).toEqual([]);
  const mutations = fetch.mock.calls
    .filter(([, init]) => init?.method !== "GET")
    .slice(1);
  expect(
    mutations.map(([url, options]) => [
      url,
      options?.method,
      options?.body && JSON.parse(String(options.body)),
      new Headers(options?.headers).get("X-Protein-Request"),
    ]),
  ).toEqual([
    [
      "/api/v1/entries",
      "POST",
      { ...serving, product_id: "42", product_revision: 3 },
      "1",
    ],
    ["/api/v1/entries/51", "PATCH", { ...move, version: 2 }, "1"],
    ["/api/v1/entries/51?version=3", "DELETE", undefined, "1"],
  ]);
});
it("не замещает выбранный день устаревшим ответом", async () => {
  const { fetch, load, diary } = setup();
  let complete!: (r: Response) => void;
  const first = new Promise<Response>((resolve) => {
    complete = resolve;
  });
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(empty))
    .mockReturnValueOnce(first)
    .mockResolvedValueOnce(Response.json(filled));
  await load(date);
  const slow = load("2027-02-01");
  await load(date);
  complete(Response.json({ ...empty, date: "2027-02-01" }));
  await slow;
  expect(fetch.mock.calls[2]?.[1]?.signal?.aborted).toBe(true);
  expect(diary.value).toEqual(filled);
});
it.each([404, 409])("при %s получает актуальные данные", async (status) => {
  const { fetch, load, diary, change, message } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(filled))
    .mockResolvedValueOnce(Response.json({}, { status }))
    .mockResolvedValueOnce(Response.json(empty));
  await load(date);
  expect(await change(entry)).toBe("conflict");
  expect(message.value).toContain("изменена или удалена");
  expect(diary.value).toEqual(empty);
});
it("не повторяет изменение после потери связи", async () => {
  const { fetch, load, diary, change, message } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(empty))
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(Response.json(filled));
  await load(date);
  await change(product, serving);
  expect(message.value).toContain("Перед повтором");
  expect(fetch).toHaveBeenCalledTimes(4);
  expect(diary.value).toEqual(filled);
});
it("после истечения сессии убирает дневник до явного обновления", async () => {
  const { fetch, load, diary, change, message } = setup();
  fetch
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(filled))
    .mockResolvedValueOnce(Response.json({}, { status: 401 }))
    .mockResolvedValueOnce(Response.json(guest))
    .mockResolvedValueOnce(Response.json(empty));
  await load(date);
  await change(entry);
  expect(message.value).toContain("завершена");
  expect(diary.value).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(3);
  await load();
  expect(fetch.mock.calls[3]?.[0]).toBe("/api/v1/session");
  expect(diary.value).toEqual(empty);
});
