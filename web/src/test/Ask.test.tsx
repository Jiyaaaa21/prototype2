import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { AskAnswer, AskCatalog } from "../api/types";
import answerJson from "./ask.answer.fixture.json";
import catalogJson from "./ask.catalog.fixture.json";
import notSureJson from "./ask.notsure.fixture.json";
import { fixture, jsonResponse, mockRoutes, renderApp } from "./helpers";

const catalog = catalogJson as unknown as AskCatalog;
const answer = answerJson as unknown as AskAnswer;
const notSure = notSureJson as unknown as AskAnswer;

async function open(post: (body?: unknown) => Response = () => jsonResponse(answer)) {
  const calls = mockRoutes({ "GET /api/ask": () => jsonResponse(catalog), "POST /api/ask": post });
  renderApp(<App />, "/ask");
  await screen.findByRole("heading", { level: 1, name: "Ask Your Business Twin" });
  return calls;
}
const posts = (calls: { method: string; body?: unknown }[]) => calls.filter((c) => c.method === "POST").map((c) => c.body);

test("shows every listed question as a chip in its group; the intro and limits are one click away", async () => {
  await open();
  expect(screen.queryByText(catalog.intro)).toBeNull();
  for (const g of catalog.groups) {
    const group = within(screen.getByRole("group", { name: g.title }));
    for (const q of g.questions) expect(group.getByRole("button", { name: q.text })).toHaveClass("qchip");
  }
  for (const l of catalog.limits) expect(screen.queryByText(l)).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "What to keep in mind" }));
  const d = within(screen.getByRole("dialog", { name: "What to keep in mind" }));
  expect(d.getByText(catalog.intro)).toBeInTheDocument();
  for (const l of catalog.limits) expect(d.getByText(l)).toBeInTheDocument();
});

test("typing a question sends only the words and shows the page's own sentences, evidence and a link to the source", async () => {
  const calls = await open();
  const user = userEvent.setup();
  const send = screen.getByRole("button", { name: "Ask" });
  expect(send).toBeDisabled();
  await user.type(screen.getByLabelText("Type a question"), "  Why did sales drop?  ");
  await user.click(send);
  const region = within(await screen.findByRole("region", { name: "Answer" }));
  expect(await region.findByText(answer.answer[0])).toBeInTheDocument();
  expect(region.getByText(answer.answer[1])).toBeInTheDocument();
  expect(posts(calls)).toEqual([{ question: "Why did sales drop?" }]);
  expect(region.getByText(`You asked: ${answer.asked}`)).toBeInTheDocument();
  expect(region.getByText(`Answered as: ${answer.question}`)).toBeInTheDocument();
  expect(region.getByText(answer.evidence!)).toHaveAttribute("title", catalog.explain[answer.evidence!]);
  expect(region.getByText(answer.note!)).toBeInTheDocument();
  expect(region.getByRole("link", { name: `See the details on ${answer.source_label}` })).toHaveAttribute("href", answer.source_path);
});

test("clicking a listed question asks it by id and does not repeat 'answered as' when the words are the same", async () => {
  const same: AskAnswer = { ...answer, asked: answer.question!, note: null };
  const calls = await open(() => jsonResponse(same));
  await userEvent.setup().click(screen.getByRole("button", { name: answer.question! }));
  const region = within(await screen.findByRole("region", { name: "Answer" }));
  expect(await region.findByText(answer.answer[0])).toBeInTheDocument();
  expect(posts(calls)).toEqual([{ question_id: answer.question_id }]);
  expect(region.queryByText(/Answered as/)).toBeNull();
  expect(region.queryByText(answer.note!)).toBeNull();
});

test("when the twin is not sure it says so, shows no figures, and offers the closest questions", async () => {
  const calls = await open(() => jsonResponse(notSure));
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Type a question"), "What is the weather like?");
  await user.click(screen.getByRole("button", { name: "Ask" }));
  const region = within(await screen.findByRole("region", { name: "Answer" }));
  expect(await region.findByText(notSure.note!)).toBeInTheDocument();
  expect(region.getByText("Insufficient evidence")).toHaveAttribute("title", catalog.explain["Insufficient evidence"]);
  expect(region.queryByRole("link")).toBeNull();
  for (const s of notSure.suggestions) expect(region.getByRole("button", { name: s.text })).toBeInTheDocument();
  calls.length = 0;
  await user.click(region.getByRole("button", { name: notSure.suggestions[0].text }));
  await waitFor(() => expect(posts(calls)).toEqual([{ question_id: notSure.suggestions[0].id }]));
});

test("an API refusal and a still-preparing page are each said plainly", async () => {
  let n = 0;
  await open(() => {
    n += 1;
    if (n === 1) return jsonResponse({ detail: "Unknown question: x" }, 404);
    return jsonResponse({ state: "preparing", detail: null, api_version: "1" }, 503);
  });
  const user = userEvent.setup();
  const btn = () => screen.getAllByRole("button", { name: catalog.groups[0].questions[0].text })[0];
  await user.click(btn());
  expect(await screen.findByRole("alert")).toHaveTextContent("Unknown question: x");
  await user.click(btn());
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("still preparing the numbers"));
});

test("the page shows an error with a retry when the question list cannot load", async () => {
  mockRoutes({ "GET /api/ask": () => jsonResponse({ state: "failed", detail: "boom", api_version: "1" }, 500) });
  renderApp(<App />, "/ask");
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /try again|retry/i })).toBeInTheDocument();
});

test("a question typed in the top bar is answered on arrival, once, from the words typed", async () => {
  const calls = mockRoutes({ "GET /api/overview": () => jsonResponse(fixture), "GET /api/ask": () => jsonResponse(catalog), "POST /api/ask": () => jsonResponse(answer) });
  renderApp(<App />, "/");
  const user = userEvent.setup();
  await user.type(screen.getByRole("textbox", { name: "Ask your twin" }), "  should I raise prices?  {Enter}");
  const region = within(await screen.findByRole("region", { name: "Answer" }));
  expect(await region.findByText(answer.answer[0])).toBeInTheDocument();
  expect(posts(calls)).toEqual([{ question: "should I raise prices?" }]);
  expect(screen.getByLabelText("Type a question")).toHaveValue("should I raise prices?");
});

test("arriving with a question in the address answers it once, even when the page re-renders", async () => {
  const calls = mockRoutes({ "GET /api/ask": () => jsonResponse(catalog), "POST /api/ask": () => jsonResponse(answer) });
  renderApp(<App />, "/ask?q=why%20did%20sales%20drop%3F");
  await within(await screen.findByRole("region", { name: "Answer" })).findByText(answer.answer[0]);
  await new Promise((r) => setTimeout(r, 100));                                  // give a repeat the chance to happen
  expect(posts(calls)).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));          // typing the same words again is the owner's choice
  await waitFor(() => expect(posts(calls)).toHaveLength(2));
  expect(posts(calls)[0]).toEqual({ question: "why did sales drop?" });
});
