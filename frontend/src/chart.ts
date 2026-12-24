import { average, display, sumAmounts, type Nutrients } from "./nutrition";
import type { ReportDay } from "./reports";

const dates = new Intl.DateTimeFormat("ru-RU", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** Дни в отчёте идут по порядку, включая дни без записей. */
export function chartSeries(days: ReportDay[], metric: keyof Nutrients) {
  const monthly = days.length > 92;
  const groups = new Map<string, ReportDay[]>();
  for (const day of days) {
    const key = monthly ? day.date.slice(0, 7) : day.date;
    const group = groups.get(key);
    if (group) group.push(day);
    else groups.set(key, [day]);
  }
  const points = Array.from(groups.values(), (group) => {
    const from = group[0]!.date;
    const to = group.at(-1)!.date;
    const sum = monthly
      ? sumAmounts(group.map((day) => day.total[metric]))
      : group[0]!.total[metric];
    // Для масштаба достаточно Number. Подпись округляем из точной суммы.
    return {
      label: monthly
        ? from.slice(5, 7) + "." + from.slice(0, 4)
        : from.slice(8) + "." + from.slice(5, 7),
      period: dates.formatRange(new Date(from), new Date(to)),
      value: Number(sum) / group.length,
      amount: monthly ? average(sum, group.length) : display(sum),
    };
  });
  return { monthly, points };
}

/** Четыре равных интервала, с шагом не меньше точности интерфейса. */
export function chartStep(peak: number) {
  if (peak === 0) return 1;
  const step = Math.max(0.1, peak / 4);
  const magnitude = 10 ** Math.floor(Math.log10(step));
  return Math.ceil(step / magnitude) * magnitude;
}

export function tickIndices(count: number, width: number) {
  const ticks = Math.min(count, Math.max(2, Math.floor(width / 108) + 1));
  return Array.from({ length: ticks }, (_, i) =>
    ticks === 1 ? 0 : Math.round(((count - 1) * i) / (ticks - 1)),
  );
}
