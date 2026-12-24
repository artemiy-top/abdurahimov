import { it, expect } from "vitest";
import { chartSeries, chartStep, tickIndices } from "./chart";

function period(length: number) {
  return Array.from({ length }, (_, i) => ({
    date: new Date(Date.UTC(2023, 11, 30 + i)).toISOString().slice(0, 10),
    total: { kcal: "0", protein: "0", fat: "0", carbs: "0" },
  }));
}

it("показывает один день и учитывает пустые дни", () => {
  const day = chartSeries(period(1), "fat");
  expect(day.monthly).toBe(false);
  expect(day.points).toMatchObject([{ label: "30.12", value: 0, amount: "0" }]);
  expect(tickIndices(1, 270)).toEqual([0]);
  expect(chartStep(0)).toBeGreaterThan(0);
});

it("до 92 дней сохраняет дневные точки и округляет только подпись", () => {
  const days = period(92);
  days[2]!.total.protein = "10.05";
  const result = chartSeries(days, "protein");
  expect(result.monthly).toBe(false);
  expect(result.points).toHaveLength(92);
  expect(result.points[2]).toMatchObject({
    label: "01.01",
    amount: "10,1",
    value: 10.05,
  });
});

it("после 92 дней считает среднее по календарным дням выбранного интервала", () => {
  const days = period(93);
  days[0]!.total.kcal = "2.1";
  days[2]!.total.kcal = "31";
  days[33]!.total.kcal = "58";
  days[92]!.total.kcal = "90";
  const result = chartSeries(days, "kcal");
  expect(result.monthly).toBe(true);
  expect(result.points).toMatchObject([
    { label: "12.2023", amount: "1,1", value: 1.05 },
    { label: "01.2024", amount: "1", value: 1 },
    { label: "02.2024", amount: "2", value: 2 },
    { label: "03.2024", amount: "2,9", value: 90 / 31 },
  ]);
});

it("различает два неполных декабря в пределах 366 дней", () => {
  const days = period(366);
  days[365]!.total.carbs = "58";
  const points = chartSeries(days, "carbs").points;
  expect(points).toHaveLength(13);
  expect(points[0]?.value).toBe(0);
  expect(days[365]?.date).toBe("2024-12-29");
  expect(points[12]?.amount).toBe("2");
});

it.each([0.001, 0.3, 1, 1.9, 42, 1839, 750000])(
  "охватывает максимум %s и сохраняет читаемую шкалу",
  (peak) => {
    const step = chartStep(peak);
    expect(step).toBeGreaterThanOrEqual(0.1);
    expect(4 * step).toBeGreaterThanOrEqual(peak);
  },
);

it("подписи на узком экране оставляют обе границы периода", () => {
  expect(tickIndices(92, 180)).toEqual([0, 91]);
  expect(tickIndices(7, 800)).toEqual([0, 1, 2, 3, 4, 5, 6]);
});
