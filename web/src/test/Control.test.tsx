import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Autopilot, ControlCompare, ControlSetup } from "../api/types";
import setupJson from "./control.setup.fixture.json";
import compareJson from "./control.compare.fixture.json";
import autoJson from "./control.autopilot.fixture.json";
import cascadeJson from "./control.cascade.fixture.json";
import twinJson from "./twin.fixture.json";
import { jsonResponse, mockRoutes, renderApp, status } from "./helpers";

const setup = setupJson as unknown as ControlSetup;
const cmp = compareJson as unknown as ControlCompare;
const auto = autoJson as unknown as Autopilot;
const cascade = cascadeJson as unknown as Autopilot;

function routes(extra: Record<string, (body?: unknown) => Response> = {}) {
  return mockRoutes({
    "GET /api/twin": () => jsonResponse(twinJson),
    "GET /api/control/setup?rule=SIMC": () => jsonResponse(setup),
    "GET /api/control/setup?rule=IMC": () => jsonResponse({ ...setup, rule: "IMC" }),
    "POST /api/control/compare": () => jsonResponse(cmp),
    "POST /api/control/autopilot": (b) => jsonResponse((b as { kind: string }).kind === "PI-Cascade" ? cascade : auto),
    ...extra,
  });
}
async function open() {
  const calls = routes();
  renderApp(<App />, "/control");
  await screen.findByRole("heading", { level: 1, name: "PI Control" });
  return calls;
}

test("PI Control is in the sidebar and the twin clock shows on it", async () => {
  await open();
  expect(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "PI Control" })).toHaveAttribute("href", "/control");
  await waitFor(() => expect(document.querySelector(".clock")).not.toBeNull());
});

test("the family shows every variant with its real name and tuned gains", async () => {
  await open();
  const fam = screen.getByRole("heading", { name: "Controller family" }).closest("section")!;
  for (const f of setup.family) {
    const card = within(fam).getByRole("article", { name: f.kind });
    expect(card).toHaveTextContent(f.name);
    if (f.kp != null) expect(card).toHaveTextContent(f.kp.toFixed(3));
  }
  const pid = setup.family.find((f) => f.kind === "PID")!;
  expect(within(fam).getByRole("article", { name: "PID" })).toHaveTextContent(pid.kd!.toFixed(3));
  expect(within(fam).getByRole("article", { name: "PI-Cascade" })).toHaveTextContent("Per loop");
});

test("the comparison ranks every variant and clicking one shows its discount path", async () => {
  await open();
  const table = await screen.findByRole("table", { name: "Variants ranked" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(cmp.variants.length);
  expect(rows[0]).toHaveTextContent(cmp.variants[0].kind);
  expect(rows[0]).toHaveTextContent(cmp.variants[0].itae.toFixed(2));
  expect(screen.getByLabelText("PI-AW discount path")).toBeInTheDocument();
  await userEvent.click(within(table).getByRole("button", { name: /^PI-Smith/ }));
  expect(screen.getByLabelText("PI-Smith discount path")).toBeInTheDocument();
});

test("moving the comparison sliders asks again with the new step and shock", async () => {
  const calls = await open();
  await screen.findByRole("table", { name: "Variants ranked" });
  fireEvent.change(screen.getByLabelText(/Demand shock/), { target: { value: "-20" } });
  await waitFor(() => expect(calls.some((c) => c.path === "/api/control/compare" && (c.body as { shock_pct: number }).shock_pct === -20)).toBe(true));
});

test("the Autopilot starts from the clock month with the server's target and shows its outcome", async () => {
  const calls = await open();
  expect(await screen.findByRole("heading", { name: `Autopilot from ${auto.clock.now_label}` })).toBeInTheDocument();
  const first = calls.find((c) => c.path === "/api/control/autopilot")!.body as { goal: string; target: unknown; kind: string };
  expect(first).toMatchObject({ goal: "orders", target: null, kind: "PI-AW" });
  await waitFor(() => expect(screen.getByLabelText("Target")).toHaveValue(Math.round(auto.target)));
  expect(screen.getByText(auto.summary.settle_label!)).toBeInTheDocument();
  expect(screen.getByLabelText("Discount by month")).toBeInTheDocument();
});

test("cascade is offered only for review stars and its result shows the months at the limit", async () => {
  const calls = await open();
  await screen.findByRole("heading", { name: /^Autopilot from/ });
  const opts = () => within(screen.getByLabelText("Controller")).getAllByRole("option").map((o) => (o as HTMLOptionElement).value);
  expect(opts()).not.toContain("PI-Cascade");
  await userEvent.click(screen.getByRole("radio", { name: "Review stars" }));
  expect(opts()).toContain("PI-Cascade");
  expect(screen.getByText("Assumption")).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Controller"), "PI-Cascade");
  await waitFor(() => expect(calls.some((c) => (c.body as { kind?: string })?.kind === "PI-Cascade")).toBe(true));
  expect(await screen.findByText("Not within 12 months")).toBeInTheDocument();
  expect(screen.getByText(`${cascade.summary.months_at_limit} months at the lever limit`)).toBeInTheDocument();
});

test("a target outside the range is flagged and not sent", async () => {
  const calls = await open();
  await screen.findByRole("heading", { name: /^Autopilot from/ });
  const box = screen.getByLabelText("Target");
  await userEvent.clear(box);
  await userEvent.type(box, "50{Enter}");
  expect(screen.getByRole("alert")).toHaveTextContent("Between 1000 and 20000");
  expect(calls.some((c) => (c.body as { target?: number })?.target === 50)).toBe(false);
});

test("the API's reason is shown when the clock month cannot look ahead", async () => {
  routes({ "POST /api/control/autopilot": () => jsonResponse({ detail: "The first clock month that can look ahead is Oct 2017." }, 422) });
  renderApp(<App />, "/control");
  expect(await screen.findByText("Cannot steer from this month")).toBeInTheDocument();
  expect(screen.getByText(/Oct 2017/)).toBeInTheDocument();
});

test("the page waits while the data is prepared", async () => {
  let n = 0;
  routes({ "GET /api/control/setup?rule=SIMC": () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(setup)) });
  renderApp(<App />, "/control");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/Preparing/));
  await screen.findByRole("heading", { level: 1, name: "PI Control" }, { timeout: 5000 });
}, 10000);


test("the orders autopilot keeps the discount within the largest discount the owner allows", async () => {
  const calls = await open();
  await screen.findByRole("heading", { name: /^Autopilot from/ });
  const slider = screen.getByLabelText(/Largest discount allowed/);
  expect(slider).toHaveValue("20");
  fireEvent.change(slider, { target: { value: "8" } });
  await waitFor(() => expect(calls.some((c) => c.path === "/api/control/autopilot" && (c.body as { max_discount?: number }).max_discount === 8)).toBe(true));
  await userEvent.click(screen.getByRole("radio", { name: "On-time delivery" }));
  expect(screen.queryByLabelText(/Largest discount allowed/)).toBeNull();
});
