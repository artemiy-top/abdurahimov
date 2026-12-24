import { onScopeDispose, ref, shallowRef } from "vue";
import { request } from "./api";
import { isNutrition, greaterThan, type Nutrients } from "./nutrition";
import type { DiaryContext } from "./useDiary";

export const metrics = [
  { id: "kcal", name: "Энергия", unit: "ккал", color: "#206e4e" },
  { id: "protein", name: "Белки", unit: "г", color: "#3265a5" },
  { id: "fat", name: "Жиры", unit: "г", color: "#b46a18" },
  { id: "carbs", name: "Углеводы", unit: "г", color: "#8454a7" },
] as const;

export const periods = {
  day: "День",
  week: "Неделя",
  month: "Месяц",
  custom: "Свой период",
};
export type Period = keyof typeof periods;
export interface Range {
  from: string;
  to: string;
}
export interface ReportDay {
  date: string;
  total: Nutrients;
}
export interface Report extends Range {
  days: ReportDay[];
  total: Nutrients;
}

const DAY = 86400000;
export const maxDays = 366;

// Даты в URL и API календарные. UTC используется только для арифметики без переходов на летнее время.
function iso(d: Date) {
  const year = d.getUTCFullYear();
  return year >= 1 && year <= 9999 ? d.toISOString().slice(0, 10) : "";
}
export function validDate(day: unknown): day is string {
  return (
    typeof day === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(day) &&
    iso(new Date(day)) === day
  );
}
export function shift(day: string, amount: number) {
  return iso(new Date(Date.parse(day) + amount * DAY));
}
export function stepDate(date: string, period: Period, direction: number) {
  if (!validDate(date)) return "";
  if (period === "month") {
    const d = new Date(date);
    d.setUTCMonth(d.getUTCMonth() + direction, 1);
    return iso(d);
  }
  return shift(date, (period === "week" ? 7 : 1) * direction);
}

export function dateRange(
  period: Period,
  anchor: string,
  custom: Range,
): Range {
  if (period === "custom") return custom;
  if (!validDate(anchor)) return { from: "", to: "" };
  if (period === "week") {
    const from = shift(anchor, -((new Date(anchor).getUTCDay() + 6) % 7));
    return { from, to: shift(from, 6) };
  }
  if (period === "month") {
    const d = new Date(anchor);
    d.setUTCMonth(d.getUTCMonth() + 1, 0);
    return { from: anchor.slice(0, 8) + "01", to: iso(d) };
  }
  return { from: anchor, to: anchor };
}

export function dayCount({ from, to }: Range) {
  return (Date.parse(to) - Date.parse(from)) / DAY + 1;
}
export function rangeError(range: Range) {
  if (!validDate(range.from) || !validDate(range.to))
    return "Укажите корректные даты периода.";
  const count = dayCount(range);
  if (count < 1) return "Дата окончания не может быть раньше даты начала.";
  return count > maxDays ? "Выберите не более 366 дней включительно." : "";
}

function validReport(data: Report | null, range: Range): data is Report {
  return (
    !!data &&
    data.from === range.from &&
    data.to === range.to &&
    isNutrition(data.total) &&
    Array.isArray(data.days) &&
    data.days.length === dayCount(range) &&
    data.days.every(
      (d, i) => d?.date === shift(range.from, i) && isNutrition(d.total),
    )
  );
}

export function peakDay(days: ReportDay[], metric: keyof Nutrients) {
  return days.reduce((best, d) =>
    greaterThan(d.total[metric], best.total[metric]) ? d : best,
  );
}

export function useReports({ expired, refreshSession }: DiaryContext) {
  const report = shallowRef<Report>();
  const loading = ref(false);
  const error = ref("");
  let reader: AbortController | undefined;

  async function load(range: Range) {
    reader?.abort();
    report.value = undefined;
    loading.value = false;
    error.value = rangeError(range);
    if (error.value) return;
    reader = new AbortController();
    const { signal } = reader;
    loading.value = true;
    try {
      const query = new URLSearchParams({ from: range.from, to: range.to });
      const response = await request(
        "reports?" + query,
        "GET",
        undefined,
        signal,
      );
      if (signal.aborted) return;
      if (response.status === 401) return expired();
      if (response.status === 409) return refreshSession();
      if (!response.ok) {
        error.value =
          response.status === 422
            ? "Проверьте границы периода."
            : "Не удалось загрузить отчёт.";
        return;
      }
      const data = await response.json();
      if (signal.aborted) return;
      if (!validReport(data, range)) {
        error.value = "Сервер вернул неполные данные.";
        return;
      }
      report.value = data;
    } catch (e) {
      if (!(
        e instanceof TypeError ||
        e instanceof DOMException ||
        e instanceof SyntaxError
      ))
        throw e;
      if (!signal.aborted)
        error.value = "Не удалось загрузить отчёт. Проверьте подключение.";
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }
  onScopeDispose(() => reader?.abort());
  return { report, error, loading, load };
}
