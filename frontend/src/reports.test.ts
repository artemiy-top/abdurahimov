import { afterEach, expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { average, sumAmounts } from "./nutrition";
import {
  dateRange,
  dayCount,
  peakDay,
  stepDate,
  rangeError,
  useReports,
  validDate,
} from "./reports";

const date = "2026-01-31";
const one = { from: date, to: date };
const next = { from: "2026-02-01", to: "2026-02-01" };
const total = { kcal: "10.01", protein: "4", fat: "2", carbs: "1" };
function response(day: string) {
  return Response.json({
    from: day,
    to: day,
    days: [{ date: day, total }],
    total,
  });
}

it("неделя начинается в понедельник и включает воскресенье", () => {
  const week = { from: "2026-01-26", to: next.to };
  for (const anchor of [week.from, date, week.to])
    expect(dateRange("week", anchor, one)).toEqual(week);
  expect(dateRange("week", "2026-01-01", one)).toEqual({
    from: "2025-12-29",
    to: "2026-01-04",
  });
});
it("месяц сохраняет календарные даты при смене года и в високосном феврале", () => {
  expect(dateRange("month", "2028-02-15", one)).toEqual({
    from: "2028-02-01",
    to: "2028-02-29",
  });
  expect(stepDate(date, "month", 1)).toBe("2026-02-01");
  expect(stepDate("2026-01-01", "month", -1)).toBe("2025-12-01");
  expect(stepDate("2028-02-28", "day", 1)).toBe("2028-02-29");
  expect(stepDate("2026-03-29", "week", 1)).toBe("2026-04-05");
});
it("учитывает оба конца периода и проверяет даты", () => {
  expect(dateRange("day", date, next)).toEqual(one);
  expect(dateRange("custom", date, next)).toEqual(next);
  expect(validDate("2026-02-29")).toBe(false);
  expect(validDate("0000-01-01")).toBe(false);
  const leap = { from: "2028-01-01", to: "2028-12-31" };
  expect(dayCount(leap)).toBe(366);
  expect(rangeError(leap)).toBe("");
  expect(rangeError({ ...leap, to: "2029-01-01" })).toContain("366");
});
it("округляет среднее после деления и сравнивает точные максимумы", () => {
  expect(average("0.15", 3)).toBe("0,1");
  expect(average("7.34", 7)).toBe("1");
  expect(sumAmounts(["0.0000000001", "2.1", "1"])).toBe("3.1000000001");
  const days = [
    { date, total },
    { date: next.to, total: { ...total, kcal: "10.011" } },
  ];
  expect(peakDay(days, "kcal").date).toBe(next.to);
  expect(peakDay(days, "fat").date).toBe(date);
});

function setup() {
  const scope = effectScope();
  const expired = vi.fn(),
    refreshSession = vi.fn();
  const state = scope.run(() =>
    useReports({ date: ref(date), expired, refreshSession }),
  )!;
  const fetch = vi.fn<typeof globalThis.fetch>();
  vi.stubGlobal("fetch", fetch);
  return { ...state, expired, refreshSession, fetch, scope };
}
afterEach(() => vi.unstubAllGlobals());

it("не выполняет запрос при обратном диапазоне и скрывает предыдущий итог", async () => {
  const s = setup();
  s.fetch.mockResolvedValueOnce(response(date));
  await s.load(one);
  expect(s.report.value?.total).toEqual(total);
  await s.load({ from: next.from, to: date });
  expect(s.fetch).toHaveBeenCalledOnce();
  expect(s.error.value).toContain("раньше");
  expect(s.report.value).toBeUndefined();
  s.scope.stop();
});
it("отменяет предыдущий запрос и игнорирует запоздавший ответ", async () => {
  const s = setup();
  let resolve!: (r: Response) => void;
  s.fetch.mockImplementationOnce(
    () => new Promise<Response>((done) => (resolve = done)),
  );
  const old = s.load(one);
  s.fetch.mockResolvedValueOnce(response(next.from));
  await s.load(next);
  expect(s.fetch.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
  resolve(response(date));
  await old;
  expect(s.report.value?.from).toBe(next.from);
  s.scope.stop();
});
it.each([401, 409, 503])("обрабатывает HTTP %s", async (status) => {
  const s = setup();
  s.fetch.mockResolvedValueOnce(new Response(null, { status }));
  await s.load(one);
  if (status === 401) expect(s.expired).toHaveBeenCalledOnce();
  else if (status === 409) expect(s.refreshSession).toHaveBeenCalledOnce();
  else expect(s.error.value).toContain("загрузить");
  expect(s.report.value).toBeUndefined();
  s.scope.stop();
});
it("отклоняет ответ за другой день и позволяет повторить загрузку", async () => {
  const s = setup();
  s.fetch
    .mockResolvedValueOnce(response(next.from))
    .mockResolvedValueOnce(response(date));
  await s.load(one);
  expect(s.error.value).toBeTruthy();
  await s.load(one);
  expect(s.error.value).toBe("");
  expect(s.report.value?.from).toBe(date);
  s.scope.stop();
});
