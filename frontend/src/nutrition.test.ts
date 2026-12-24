import { describe, it, expect } from "vitest";
import { normalizeGrams, display, summary } from "./nutrition";

describe("Вес", () => {
  it.each([
    "",
    "0",
    "0,000",
    "-1",
    "1e3",
    "1,5.2",
    "1000000",
    "1.0001",
    "abc",
    ".",
    "2.",
  ])("отклоняет %s", (input) => {
    expect(normalizeGrams(input)).toBeNull();
  });
  it.each([
    ["0,001", "0.001"],
    [" 0150,2 ", "150.2"],
    ["999999.999", "999999.999"],
  ])("принимает %s", (input, expected) => {
    expect(normalizeGrams(input)).toBe(expected);
  });
});

it("рассчитывает КБЖУ до округления", () => {
  expect(
    summary({ kcal: "61", protein: "3.47", fat: "3.25", carbs: "4.66" }, "150"),
  ).toEqual({ energy: "91,5", protein: "5,2", fat: "4,9", carbs: "7" });
  expect(display("1.45")).toBe("1,5");
  expect(display("1.44999999999999999")).toBe("1,4");
  expect(display("50", "0.1")).toBe("0,1");
  expect(display("0.04")).toBe("0");
  expect(display("0.08")).toBe("0,1");
});
