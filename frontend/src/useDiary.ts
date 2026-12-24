import { ref, shallowRef, onScopeDispose } from "vue";
import { request } from "./api";
import { isNutrition, normalizeGrams, type Nutrients } from "./nutrition";
import type { Product } from "./useProductSearch";

export const meals = {
  breakfast: "Завтрак",
  lunch: "Обед",
  dinner: "Ужин",
  snack: "Перекус",
};
export interface Serving {
  date: string;
  meal: keyof typeof meals;
  grams: string;
}
export interface Entry extends Serving {
  id: string;
  version: number;
  display_name: string;
  per_100g: Nutrients;
  portion: Nutrients;
}
interface Diary {
  date: string;
  entries: Entry[];
  total: Nutrients;
}
function validEntry(entry: Entry, date: string) {
  return (
    entry &&
    entry.date === date &&
    typeof entry.id === "string" &&
    /^\d+$/.test(entry.id) &&
    Number.isInteger(entry.version) &&
    typeof entry.display_name === "string" &&
    Object.hasOwn(meals, entry.meal) &&
    typeof entry.grams === "string" &&
    normalizeGrams(entry.grams) &&
    isNutrition(entry.per_100g) &&
    isNutrition(entry.portion)
  );
}
export function localDate(now = new Date()) {
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
}

export function useDiary() {
  const date = ref(localDate());
  const diary = shallowRef<Diary>();
  const message = ref("");
  const loading = ref(false);
  const saving = ref(false);
  let session = false;
  let reader: AbortController | undefined;

  function expired() {
    session = false;
    diary.value = undefined;
    message.value = "Гостевая сессия завершена. Откройте дневник заново.";
  }

  async function load(day = date.value, notice = "") {
    if (saving.value || (!session && loading.value)) return;
    reader?.abort();
    reader = new AbortController();
    const { signal } = reader;
    date.value = day;
    loading.value = true;
    message.value = notice;
    diary.value = undefined;
    const failure = () => {
      message.value = [
        notice,
        "Не удалось загрузить дневник. Проверьте подключение и разрешите cookie.",
      ]
        .join(" ")
        .trim();
    };
    try {
      if (!session) {
        const open = await request("session", "POST", undefined, signal);
        if (open.status === 429) {
          message.value =
            "Слишком много новых сессий. Повторите попытку позже.";
          return;
        }
        if (open.status === 403) {
          message.value =
            "Не удалось открыть сессию. Перейдите на сайт Protein и перезагрузите страницу.";
          return;
        }
        if (!open.ok || (await open.json())?.mode !== "guest") return failure();
        session = true;
      }
      if (signal.aborted) return;
      const response = await request(
        "diary?" + new URLSearchParams({ date: day }),
        "GET",
        undefined,
        signal,
      );
      if (signal.aborted) return;
      if (response.status === 401) return expired();
      if (!response.ok) return failure();
      const data: Diary = await response.json();
      if (signal.aborted) return;
      if (
        data?.date !== day ||
        !isNutrition(data.total) ||
        !Array.isArray(data.entries) ||
        !data.entries.every((e) => validEntry(e, day))
      )
        return failure();
      diary.value = data;
    } catch (error) {
      if (!(
        error instanceof TypeError ||
        error instanceof SyntaxError ||
        error instanceof DOMException
      ))
        throw error;
      if (!signal.aborted) failure();
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }

  async function change(item: Product | Entry, serving?: Serving) {
    if (!diary.value || saving.value || loading.value) return;
    saving.value = true;
    let status = 0;
    try {
      let response: Response;
      if ("version" in item) {
        const path = "entries/" + item.id;
        response = serving
          ? await request(path, "PATCH", { ...serving, version: item.version })
          : await request(path + "?version=" + item.version, "DELETE");
      } else {
        if (!serving) return;
        response = await request("entries", "POST", {
          ...serving,
          product_id: item.id,
          product_revision: item.revision,
        });
      }
      status = response.status;
    } catch (error) {
      if (!(error instanceof TypeError || error instanceof DOMException))
        throw error;
    } finally {
      saving.value = false;
    }
    if (reader?.signal.aborted) return;
    if (status === 401) return expired();
    if (status === 404 || status === 409) {
      await load(
        date.value,
        "version" in item
          ? "Запись уже изменена или удалена. Проверьте актуальные данные."
          : "Карточка изменилась. Выберите продукт заново.",
      );
      return "conflict";
    }
    if (status >= 200 && status < 300) {
      await load(serving?.date);
      return "success";
    }
    const reason =
      status === 422
        ? "Проверьте вес порции, дату и приём пищи."
        : status === 403
          ? "Сервер отклонил изменение. Перезагрузите страницу."
          : "Не удалось подтвердить изменение. Перед повтором проверьте записи в дневнике.";
    await load(date.value, reason);
  }
  onScopeDispose(() => reader?.abort());
  return { date, diary, loading, saving, message, load, change };
}
