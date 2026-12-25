import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Assistant } from "./assistant";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const reply = {
  conversation_id: "c1",
  message: {
    id: "m2",
    role: "assistant",
    text: "",
    created_at: "2026-03-01T10:00:00Z",
    trace: [
      {
        agent: "Tracking Agent",
        tool: "shipment_status",
        args: { reference: "SHP-1" },
        status: "ok",
        duration_ms: 12,
        error: null,
      },
    ],
    answer: {
      sections: [
        {
          tool: "shipment_status",
          title: "Shipment status",
          agent: "Tracking Agent",
          source: "Shipment records and tracking events",
          as_of: "2026-03-01T10:00:00Z",
          statements: [
            {
              kind: "fact",
              text: "SHP-1 is in transit.",
              links: [{ type: "shipment", id: "s1", label: "SHP-1" }],
            },
            { kind: "prediction", text: "Estimated delivery 4 Mar 2026.", links: [] },
          ],
        },
      ],
      limitations: ["Tools were chosen by a simulated planner."],
      suggestions: [],
    },
  },
};

/** Lists nothing until asked, then accepts one question. */
function server(status = 200, body: object = reply) {
  const asked: unknown[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (init.method === "POST") {
      asked.push(JSON.parse(init.body as string));
      return new Response(JSON.stringify(body), { status });
    }
    return new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 });
  });
  return asked;
}

const box = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Your question" });
const askButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Ask" });
const send = (question: string) => {
  fireEvent.change(box(), { target: { value: question } });
  fireEvent.click(askButton());
};

describe("Assistant", () => {
  it("shows what kind of statement each line is, its records and where it came from", async () => {
    const asked = server();
    render(<Assistant />);
    send("Status of SHP-1");
    await waitFor(() => expect(screen.getByText("SHP-1 is in transit.")).toBeDefined());
    expect(asked).toEqual([{ question: "Status of SHP-1", conversation_id: null }]);
    expect(screen.getByText("Status of SHP-1")).toBeDefined();
    expect(screen.getByText("Fact")).toBeDefined();
    expect(screen.getByText("Prediction")).toBeDefined();
    expect(screen.getByRole("link", { name: "SHP-1" }).getAttribute("href")).toBe("/shipments/s1");
    expect(screen.getByText(/Shipment records and tracking events/)).toBeDefined();
    expect(screen.getByText(/simulated planner/)).toBeDefined();
    expect(screen.getByText("How this was answered")).toBeDefined();
    expect(box().value).toBe("");
  });

  it("asks a follow-up in the same conversation", async () => {
    const asked = server();
    render(<Assistant />);
    send("Status of SHP-1");
    await waitFor(() => expect(box().value).toBe(""));
    send("why has it not moved?");
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[1]).toEqual({ question: "why has it not moved?", conversation_id: "c1" });
  });

  it("keeps the question and says why when it is refused", async () => {
    server(429, { error: { code: "too_many_questions", message: "Wait a minute" } });
    render(<Assistant />);
    send("weekly report");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Wait a minute"));
    expect(box().value).toBe("weekly report");
  });
});
