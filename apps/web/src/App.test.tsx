import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const itinerary = {
  request: {},
  itinerary: {
    items: [{
      spot: {
        id: "drift-ice-museum",
        name: "オホーツク流氷館",
        description: "流氷をテーマにした展示施設です。",
        source: {
          name: "網走観光協会",
          url: "https://www.abashiri.jp/",
          retrieved_at: "2026-08-01T09:00:00",
          needs_confirmation: true,
        },
      },
      start_at: "2026-08-06T10:25:00",
      end_at: "2026-08-06T11:25:00",
      travel_minutes: 25,
      travel_minutes_by_mode: {
        walk: 20,
        car: 12,
      },
      kind: "visit",
      selection_reason: "流氷を見たいという希望に合うため選びました。",
    }],
    alternatives: [{
      spot: {
        id: "tentozan-observatory",
        name: "天都山展望台",
        description: "網走湖とオホーツク海を望む展望スポットです。",
        source: {
          name: "網走観光協会",
          url: "https://www.abashiri.jp/",
          retrieved_at: "2026-08-01T09:00:00",
          needs_confirmation: false,
        },
      },
      start_at: "2026-08-06T10:25:00",
      end_at: "2026-08-06T11:00:00",
      travel_minutes: 25,
      travel_minutes_by_mode: {
        walk: 20,
        car: 12,
      },
      kind: "visit",
      selection_reason: "旅程の観光先と入れ替えても、営業時間・予算・移動時間の条件を満たします。",
    }],
    excluded: [],
    total_cost_yen: 1000,
    summary: "条件に合う旅程を作成しました。",
    assumptions: [],
  },
  missing_information: [],
};

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("App", () => {
  it("renders the concierge request form", () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: "海のそばで、あなたの時間をほどく。" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "旅の相談をはじめる" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "旅を相談する" })).toBeEnabled();
    expect(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。")).toHaveValue("");
    expect(screen.queryByRole("heading", { name: "旅のしおり" })).not.toBeInTheDocument();
  });

  it("moves focus to the request after starting from the hero", () => {
    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "旅の相談をはじめる" }));

    expect(screen.getByLabelText("大人")).toHaveFocus();
  });

  it("shows the concierge review state while waiting for an itinerary", async () => {
    let resolveResponse: (response: Response) => void;
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise((resolve) => { resolveResponse = resolve; }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    expect(await screen.findByRole("heading", { name: "コンシェルジュが旅を検討中です" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveClass("loading-overlay");
    expect(screen.getByText("網走メモ")).toBeInTheDocument();
    resolveResponse!(new Response(`event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 }));
  });

  it("rotates Abashiri trivia every 10 seconds while waiting", async () => {
    let resolveResponse: (response: Response) => void;
    vi.useFakeTimers();
    vi.spyOn(Math, "random")
      .mockReturnValueOnce(0)
      .mockReturnValueOnce(0)
      .mockReturnValueOnce(0.1);
    vi.spyOn(globalThis, "fetch").mockReturnValue(new Promise((resolve) => { resolveResponse = resolve; }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    expect(screen.getByText(/網走はオホーツク海に面し/)).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(screen.getByText(/モヨロ貝塚は/)).toBeInTheDocument();
    resolveResponse!(new Response(`event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 }));
  });

  it("shows an itinerary returned by the API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: progress\ndata: 条件を整理しています\n\nevent: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`,
      { status: 200 },
    ));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    await waitFor(() => expect(screen.getByRole("heading", { name: "オホーツク流氷館" })).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/conversations/stream"),
      expect.objectContaining({ body: expect.stringContaining('"message":"流氷を見たいです"') }),
    );
    expect(screen.getByText("条件に合う旅程を作成しました。")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "旅のしおり" })).toBeInTheDocument();
    expect(screen.getAllByText("移動目安: 車 約12分 / 徒歩 約20分")).toHaveLength(2);
    expect(screen.getByRole("heading", { name: "入れ替え候補" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "天都山展望台" })).toBeInTheDocument();
    expect(screen.getByText("旅程の観光先と入れ替えても、営業時間・予算・移動時間の条件を満たします。")).toBeInTheDocument();
  });

  it("sends structured intake preferences with an optional memo", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 },
    ));
    render(<App />);

    fireEvent.change(screen.getByLabelText("大人"), { target: { value: "2" } });
    fireEvent.click(screen.getByLabelText("車"));
    fireEvent.click(screen.getByLabelText("景色"));
    fireEvent.click(screen.getByLabelText("屋内の立ち寄り先を優先する"));
    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), { target: { value: "港から出発" } });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const request = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(request).toMatchObject({
      message: "港から出発",
      adult_count: 2,
      travel_modes: ["walk", "transit", "car"],
      interests: ["view"],
      walking_load: "standard",
      prefer_indoor: true,
    });
  });

  it("explains when the API cannot create an itinerary", async () => {
    const emptyPlan = {
      ...itinerary,
      itinerary: { ...itinerary.itinerary, items: [] },
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: itinerary\ndata: ${JSON.stringify(emptyPlan)}\n\n`,
      { status: 200 },
    ));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    expect(await screen.findByText(/条件に合う行程を作成できませんでした/)).toBeInTheDocument();
  });

  it("shows review reasons when no feasible itinerary is returned", async () => {
    const infeasiblePlan = {
      ...itinerary,
      itinerary: null,
      missing_information: ["指定条件をすべて満たす旅程は見つかりませんでした"],
      review: {
        attempts: 3,
        rechecked_agents: ["food"],
        issues: [{ type: "meal_preference", message: "希望する食事内容に合う店舗を確保できませんでした" }],
      },
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: itinerary\ndata: ${JSON.stringify(infeasiblePlan)}\n\n`, { status: 200 },
    ));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "網走で肉料理のランチにしたいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    expect(await screen.findByRole("heading", { name: "この条件では旅程を確定できませんでした。" })).toBeInTheDocument();
    expect(screen.getByText("希望する食事内容に合う店舗を確保できませんでした")).toBeInTheDocument();
    expect(screen.getByText("再検討: 3 回")).toBeInTheDocument();
  });

  it("renders an itinerary before the SSE connection closes", async () => {
    let streamController: ReadableStreamDefaultController<Uint8Array>;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        streamController = controller;
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(stream, { status: 200 }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    await act(async () => {
      streamController!.enqueue(
        new TextEncoder().encode(`event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`),
      );
    });

    expect(await screen.findByRole("heading", { name: "旅のしおり" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
    streamController!.close();
  });

  it("keeps alternatives and replanning controls out of the PDF capture area", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 },
    ));
    const { container } = render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    await screen.findByRole("heading", { name: "入れ替え候補" });
    const printArea = container.querySelector(".itinerary-print-area");

    expect(printArea).not.toContainElement(screen.getByRole("heading", { name: "入れ替え候補" }));
    expect(printArea).not.toContainElement(screen.getByRole("heading", { name: "旅の途中でも、予定は変えられます。" }));
    expect(screen.getByRole("button", { name: "PDFでダウンロード" })).toHaveClass("pdf-download");
  });

  it("scrolls to the replanning section from the adjust route button", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 },
    ));
    const { container } = render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));

    await screen.findByRole("heading", { name: "旅の途中でも、予定は変えられます。" });
    const replanSection = container.querySelector(".replan") as HTMLElement;
    const scrollIntoView = vi.fn();
    replanSection.scrollIntoView = scrollIntoView;

    fireEvent.click(screen.getByRole("button", { name: "旅程を調整する" }));

    expect(scrollIntoView).toHaveBeenCalled();
    expect(screen.getByLabelText("再計画条件")).toHaveFocus();
  });

  it("sends the selected replacement candidate when replanning", async () => {
    const replanned = {
      ...itinerary,
      request: { preferred_spot_id: "tentozan-observatory" },
      itinerary: { ...itinerary.itinerary, items: itinerary.itinerary.alternatives },
      diff: { added_spot_ids: ["tentozan-observatory"], removed_spot_ids: ["drift-ice-museum"], agent_recommendations: [] },
    };
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(`event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(replanned), { status: 200 }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));
    await screen.findByRole("heading", { name: "天都山展望台" });

    fireEvent.click(screen.getByRole("button", { name: "この候補に入れ替える" }));
    fireEvent.click(screen.getByRole("button", { name: "この条件で見直す" }));

    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining("/api/conversations/replan"),
      expect.objectContaining({ body: expect.stringContaining('"previous_itinerary"') }),
    ));
    const sentBody = JSON.parse((fetchMock.mock.lastCall?.[1] as RequestInit).body as string);
    expect(sentBody.previous_itinerary.excluded).toEqual([]);
    expect(screen.getAllByRole("heading", { name: "天都山展望台" })).not.toHaveLength(0);
  });

  it("renders the latest result after two consecutive replans", async () => {
    const firstReplan = {
      ...itinerary,
      request: { ...itinerary.request, avoided_meal_tags: ["seafood"] },
      itinerary: {
        ...itinerary.itinerary,
        items: [{ ...itinerary.itinerary.items[0] }, {
          ...itinerary.itinerary.items[0],
          spot: { ...itinerary.itinerary.items[0].spot, id: "estimated-meal", name: "食事（店舗未指定）" },
          kind: "meal",
        }],
      },
      diff: { added_spot_ids: [], removed_spot_ids: [], agent_recommendations: [] },
      review: { attempts: 4, rechecked_agents: ["food"], issues: [{ type: "meal_preference", message: "希望する食事内容に合う店舗を確保できませんでした" }] },
      missing_information: [],
    };
    const secondReplan = {
      ...firstReplan,
      request: { ...itinerary.request, avoided_meal_tags: [], required_meal_tags: ["meat"] },
      itinerary: {
        ...itinerary.itinerary,
        items: [{ ...itinerary.itinerary.items[0] }, {
          ...itinerary.itinerary.items[0],
          spot: { ...itinerary.itinerary.items[0].spot, id: "meat-meal", name: "肉料理の店" },
          kind: "meal",
        }],
      },
      review: { attempts: 1, rechecked_agents: [], issues: [] },
    };
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(`event: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`, { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(firstReplan), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(secondReplan), { status: 200 }));
    render(<App />);

    fireEvent.change(screen.getByLabelText("出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。"), { target: { value: "食事も楽しみたいです" } });
    fireEvent.click(screen.getByRole("button", { name: "旅を相談する" }));
    await screen.findByRole("heading", { name: "旅のしおり" });
    fireEvent.change(screen.getByRole("textbox", { name: "再計画条件" }), { target: { value: "海鮮を避けてください" } });
    fireEvent.click(screen.getByRole("button", { name: "この条件で見直す" }));
    await screen.findByRole("heading", { name: "食事（店舗未指定）" });
    fireEvent.change(screen.getByRole("textbox", { name: "再計画条件" }), { target: { value: "肉料理に変更してください" } });
    fireEvent.click(screen.getByRole("button", { name: "この条件で見直す" }));

    expect(await screen.findByRole("heading", { name: "肉料理の店" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "食事（店舗未指定）" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const lastRequest = JSON.parse(String(fetchMock.mock.calls[2][1]?.body));
    expect(lastRequest.previous_itinerary.items.some((item: { spot: { id: string } }) => item.spot.id === "estimated-meal")).toBe(true);
  });
});
