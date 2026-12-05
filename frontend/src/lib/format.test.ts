import { describe, expect, it } from "vitest";
import { ms, num, pct } from "./format";
import { en, es } from "../i18n/dictionary";

function keys(value: unknown, prefix = ""): string[] {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return [prefix];
  return Object.entries(value as Record<string, unknown>).flatMap(([key, item]) => keys(item, prefix ? `${prefix}.${key}` : key));
}

describe("format", () => {
  it("keeps missing metrics as N/A", () => {
    expect(pct(null)).toBe("N/A");
    expect(ms(undefined)).toBe("N/A");
    expect(num(0)).toBe("0.00");
    expect(pct(0.955)).toBe("95.5%");
  });
});

describe("i18n", () => {
  it("ships the same keys in Spanish and English", () => {
    expect(keys(en).sort()).toEqual(keys(es).sort());
  });
});
