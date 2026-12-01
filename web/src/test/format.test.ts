import { compactMoney, formatDateTime, integer, monthLabel, monthShort, prettySpan, signed } from "../format";

test("month labels", () => {
  expect(monthLabel("2018-08")).toBe("Aug 2018");
  expect(monthShort("2017-01")).toBe("Jan 17");
});

test("spans within a year and across years", () => {
  expect(prettySpan("2018-06 to 2018-08")).toBe("Jun to Aug 2018");
  expect(prettySpan("2017-11 to 2018-01")).toBe("Nov 2017 to Jan 2018");
});

test("money, integers and signs are formatting only", () => {
  expect(compactMoney(13_541_712.78)).toBe("R$ 13.5M");
  expect(compactMoney(850_000)).toBe("R$ 850k");
  expect(compactMoney(420)).toBe("R$ 420");
  expect(integer(99092)).toBe("99,092");
  expect(signed(0.0123, 3)).toBe("+0.012");
  expect(signed(-0.5, 1)).toBe("-0.5");
  expect(signed(0, 2)).toBe("0.00");
});

test("an unparseable timestamp is shown as given", () => {
  expect(formatDateTime("not a date")).toBe("not a date");
  expect(formatDateTime("2026-11-29T09:44:52+00:00")).toMatch(/2026/);
});
