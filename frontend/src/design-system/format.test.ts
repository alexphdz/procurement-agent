import * as f from "./format";

const NOW = new Date(2026, 11, 10, 15, 0, 0); // 10 Dec 2026, 15:00 local

describe("data formats (spec §17)", () => {
  test("money: thousands separator, always 2 decimals, ISO code; dash when unknown", () => {
    expect(f.money(10000, "MXN")).toBe("10,000.00 MXN");
    expect(f.money(17960, "USD")).toBe("17,960.00 USD");
    expect(f.money(0.5)).toBe("0.50");
    expect(f.money(null, "MXN")).toBe("—");
    expect(f.money(Number.NaN, "MXN")).toBe("—");
  });

  test("day: year only when it is not the current year; date-only strings stay on their day", () => {
    expect(f.day("2026-12-09", NOW)).toBe("9 Dec");
    expect(f.day("2025-03-01", NOW)).toBe("1 Mar 2025");
    expect(f.day(new Date(2026, 0, 31), NOW)).toBe("31 Jan");
    expect(f.day(null, NOW)).toBe("—");
  });

  test("time: 24 h", () => {
    expect(f.time(new Date(2026, 11, 10, 9, 5))).toBe("09:05");
    expect(f.time(new Date(2026, 11, 10, 21, 40))).toBe("21:40");
  });

  test("relative time for feeds", () => {
    const ago = (s: number) => new Date(NOW.getTime() - s * 1000);
    expect(f.relative(ago(20), NOW)).toBe("just now");
    expect(f.relative(ago(12 * 60), NOW)).toBe("12 min ago");
    expect(f.relative(ago(3 * 3600), NOW)).toBe("3 h ago");
    expect(f.relative(ago(3 * 86400), NOW)).toBe("7 Dec");
  });

  test("age for queue rows", () => {
    const ago = (m: number) => new Date(NOW.getTime() - m * 60000);
    expect(f.age(ago(0), NOW)).toBe("now");
    expect(f.age(ago(12), NOW)).toBe("12 min");
    expect(f.age(ago(180), NOW)).toBe("3 h");
    expect(f.age(ago(2 * 1440), NOW)).toBe("2 d");
  });

  test("deadline in words", () => {
    expect(f.deadline("2026-12-13", NOW)).toBe("closes in 3 days");
    expect(f.deadline("2026-12-11", NOW)).toBe("closes tomorrow");
    expect(f.deadline("2026-12-10", NOW)).toBe("closes today");
    expect(f.deadline("2026-12-09", NOW)).toBe("deadline passed");
  });

  test("lead time, quantity, score, history %, similarity, AI cost", () => {
    expect(f.leadTime(4)).toBe("4 d");
    expect(f.leadTime(null)).toBe("—");
    expect(f.quantity(2000, "piece")).toBe("2,000 piece");
    expect(f.quantity(40, "box")).toBe("40 box");
    expect(f.quantity(2.5, "kg")).toBe("2.5 kg");
    expect(f.quantity(null, "box")).toBe("? box");
    expect(f.score(0.875)).toBe("87.5");
    expect(f.score(null)).toBe("—");
    expect(f.vsMedian(6.2)).toBe("+6.2% vs median");
    expect(f.signedPct(-3)).toBe("-3.0%");
    expect(f.signedPct(-0.01)).toBe("0.0%");
    expect(f.similarity(0.8333)).toBe("0.83");
    expect(f.aiCost(0.01234)).toBe("$0.0123");
  });

  test("counts and plurals", () => {
    expect(f.count(1250)).toBe("1,250");
    expect(f.plural(1, "supplier")).toBe("1 supplier");
    expect(f.plural(4, "supplier")).toBe("4 suppliers");
    expect(f.plural(2, "reply", "replies")).toBe("2 replies");
  });
});
