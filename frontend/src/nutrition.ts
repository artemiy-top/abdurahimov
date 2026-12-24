export type Nutrients = Record<"kcal" | "protein" | "fat" | "carbs", string>;

export function isNutrition(value: unknown): value is Nutrients {
  if (!value || typeof value !== "object") return false;
  const n = value as Partial<Nutrients>;
  return [n.kcal, n.protein, n.fat, n.carbs].every(
    (v) => typeof v === "string" && /^\d+(?:\.\d+)?$/.test(v),
  );
}

export function normalizeGrams(input: string): string | null {
  const grams = input
    .trim()
    .replace(",", ".")
    .replace(/^0+(?=\d)/, "");
  return /^\d{1,6}(?:\.\d{1,3})?$/.test(grams) && /[1-9]/.test(grams)
    ? grams
    : null;
}

function fraction(value: string) {
  const [, decimals = ""] = value.split(".");
  return {
    numerator: BigInt(value.replace(".", "")),
    denominator: 10n ** BigInt(decimals.length),
  };
}

function roundedTenths(numerator: bigint, divisor: bigint) {
  const tenths = (numerator + divisor / 2n) / divisor;
  return (
    String(tenths / 10n) + (tenths % 10n ? "," + String(tenths % 10n) : "")
  );
}

/** Округление после деления точного итога на число календарных дней. */
export function average(amount: string, count: number) {
  const n = fraction(amount);
  return roundedTenths(n.numerator * 10n, n.denominator * BigInt(count));
}

/** Сумма значений API без промежуточного округления. */
export function sumAmounts(amounts: string[]) {
  const scale = amounts.reduce(
    (max, v) => Math.max(max, v.split(".")[1]?.length ?? 0),
    0,
  );
  const unit = 10n ** BigInt(scale);
  let total = 0n;
  for (const amount of amounts) {
    const n = fraction(amount);
    total += n.numerator * (unit / n.denominator);
  }
  const decimals = String(total % unit)
    .padStart(scale, "0")
    .replace(/0+$/, "");
  return String(total / unit) + (decimals ? "." + decimals : "");
}

export function greaterThan(a: string, b: string) {
  const x = fraction(a),
    y = fraction(b);
  return x.numerator * y.denominator > y.numerator * x.denominator;
}

/** Без веса показывает готовое значение API, с весом пересчитывает на порцию. */
export function display(amount: string, grams = "100") {
  const n = fraction(amount);
  const g = fraction(grams);
  // Делим на 100 г и умножаем на 10 для округления до десятых.
  const divisor = n.denominator * g.denominator * 10n;
  return roundedTenths(n.numerator * g.numerator, divisor);
}

export function summary(n: Nutrients, grams?: string) {
  return {
    energy: display(n.kcal, grams),
    protein: display(n.protein, grams),
    fat: display(n.fat, grams),
    carbs: display(n.carbs, grams),
  };
}
