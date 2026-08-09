import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    alternatives: [],
    excluded: [],
    total_cost_yen: 1000,
    summary: "条件に合う旅程を作成しました。",
    assumptions: [],
  },
  missing_information: [],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("App", () => {
  it("renders the concierge request form", () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: "今日の網走を、無理なく巡る。" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "提案を作る" })).toBeEnabled();
    expect(screen.getByPlaceholderText("今、網走駅にいます。18時までに駅へ戻りたいです。車はありません。網走らしい景色と食事を楽しみたいです。")).toHaveValue("");
  });

  it("shows an itinerary returned by the API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(
      `event: progress\ndata: 条件を整理しています\n\nevent: itinerary\ndata: ${JSON.stringify(itinerary)}\n\n`,
      { status: 200 },
    ));
    render(<App />);

    fireEvent.change(screen.getByLabelText("行きたいこと、使える時間、移動手段"), {
      target: { value: "流氷を見たいです" },
    });
    fireEvent.click(screen.getByRole("button", { name: "提案を作る" }));

    await waitFor(() => expect(screen.getByRole("heading", { name: "オホーツク流氷館" })).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/conversations/stream"),
      expect.objectContaining({ body: JSON.stringify({ message: "流氷を見たいです" }) }),
    );
    expect(screen.getByText("条件に合う旅程を作成しました。")).toBeInTheDocument();
    expect(screen.getByText("観光・移動目安: 徒歩 約20分 / 車 約12分")).toBeInTheDocument();
  });
});
