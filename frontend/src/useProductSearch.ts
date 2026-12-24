import { onScopeDispose, ref, shallowRef, watch } from "vue";

type Nutrients = Record<"kcal" | "protein" | "fat" | "carbs", string>;

interface Product {
  id: string;
  original_name: string;
  name_ru: string | null;
  brand: string | null;
  per_100g: Nutrients;
}

type SearchState =
  | { status: "idle" | "loading" | "invalid" | "error" }
  | { status: "ready"; items: Product[] };

function isProduct(value: unknown): value is Product {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<Product>;
  const nutrients = item.per_100g;
  return (
    typeof item.id === "string" &&
    typeof item.original_name === "string" &&
    (item.name_ru === null || typeof item.name_ru === "string") &&
    (item.brand === null || typeof item.brand === "string") &&
    !!nutrients &&
    [nutrients.kcal, nutrients.protein, nutrients.fat, nutrients.carbs].every(
      (n) => typeof n === "string" && /^\d+(?:\.\d+)?$/.test(n),
    )
  );
}

async function lookup(q: string, signal: AbortSignal): Promise<SearchState> {
  const params = new URLSearchParams({ q, limit: "10" });
  try {
    const response = await fetch(`/api/v1/products?${params}`, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(6000)]),
    });
    if (response.status === 422) return { status: "invalid" };
    if (!response.ok) return { status: "error" };

    const data: unknown = await response.json();
    if (
      typeof data === "object" &&
      data !== null &&
      "items" in data &&
      Array.isArray(data.items) &&
      data.items.every(isProduct)
    ) {
      return { status: "ready", items: data.items };
    }
    return { status: "error" };
  } catch (error) {
    if (
      error instanceof TypeError ||
      error instanceof SyntaxError ||
      error instanceof DOMException
    ) {
      return { status: "error" };
    }
    throw error;
  }
}

/** Откладывает поиск при наборе и запускает его сразу при отправке формы. */
export function useProductSearch() {
  const query = ref("");
  const state = shallowRef<SearchState>({ status: "idle" });
  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;

  function cancel() {
    clearTimeout(timer);
    controller?.abort();
  }

  function search(delay = 0) {
    cancel();
    const q = query.value.trim();
    if (!q) {
      state.value = { status: "idle" };
      return;
    }
    if (q.length > 120 || !/[\p{L}\p{N}]/u.test(q)) {
      state.value = { status: "invalid" };
      return;
    }

    state.value = { status: "loading" };
    controller = new AbortController();
    const { signal } = controller;
    timer = setTimeout(async () => {
      const result = await lookup(q, signal);
      // При отмене ответ уже мог поступить и находиться на этапе чтения JSON.
      if (!signal.aborted) state.value = result;
    }, delay);
  }

  watch(query, () => search(250), { flush: "sync" });
  onScopeDispose(cancel);
  return { query, state, search };
}
