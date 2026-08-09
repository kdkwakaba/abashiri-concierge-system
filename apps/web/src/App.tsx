import { useState } from "react";
import type { FormEvent } from "react";

type Source = { name: string; url: string; retrieved_at: string; needs_confirmation: boolean };
type Spot = { id: string; name: string; description: string; source: Source };
type Item = {
  spot: Spot;
  start_at: string;
  end_at: string;
  travel_minutes: number;
  travel_minutes_by_mode: { walk: number; car: number };
  kind: "visit" | "meal";
  selection_reason: string;
};
type Plan = {
  request: Record<string, unknown>;
  itinerary: {
    items: Item[];
    alternatives: Spot[];
    excluded: { spot_id: string; spot_name: string; reason: string }[];
    total_cost_yen: number;
    summary: string;
    assumptions: string[];
  };
  missing_information: string[];
};

const example = "今、網走駅にいます。18時までに駅へ戻りたいです。車はありません。網走らしい景色と食事を楽しみたいです。";
const apiBaseUrl = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const apiUrl = `${apiBaseUrl}/api/conversations/stream`;

function formatTime(value: string) {
  return new Intl.DateTimeFormat("ja-JP", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("ja-JP", { month: "short", day: "numeric" }).format(new Date(value));
}

export function App() {
  const [message, setMessage] = useState("");
  const [progress, setProgress] = useState<string[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [replanMessage, setReplanMessage] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setPlan(null);
    setProgress([]);
    try {
      const response = await fetch(apiUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(detail?.detail ?? "旅程の作成に失敗しました。");
      }
      for (const eventBlock of (await response.text()).trim().split("\n\n")) {
        const [event, data] = eventBlock.split("\n");
        if (event === "event: progress") setProgress((items) => [...items, data.replace("data: ", "")]);
        if (event === "event: itinerary") setPlan(JSON.parse(data.replace("data: ", "")) as Plan);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
    } finally {
      setLoading(false);
    }
  }

  async function replan() {
    if (!plan || !replanMessage.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(apiUrl.replace("/stream", "/replan"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request: plan.request, update_message: replanMessage }),
      });
      if (!response.ok) throw new Error("再計画の作成に失敗しました。");
      const result = (await response.json()) as Plan;
      setPlan(result);
      setProgress(["条件を更新し、制約を再検証しました。"]);
      setReplanMessage("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app-shell">
      <header className="masthead">
        <div>
          <p className="eyebrow">ABASHIRI CONCIERGE</p>
          <h1>今日の網走を、無理なく巡る。</h1>
        </div>
        <p className="masthead-note">Foundry と API で旅程を提案</p>
      </header>
      <section className="conversation" aria-labelledby="request-title">
        <div className="section-heading"><p className="section-number">01</p><h2 id="request-title">希望を聞かせてください</h2></div>
        <form onSubmit={submit}>
          <label htmlFor="trip-message">行きたいこと、使える時間、移動手段</label>
          <textarea id="trip-message" value={message} onChange={(event) => setMessage(event.target.value)} rows={5} placeholder={example} required />
          <div className="form-footer">
            <p>Foundry が条件を読み取り、API が営業時間・予算・移動時間を確認して提案します。</p>
            <button type="submit" disabled={loading}>{loading ? "旅程を組み立て中" : "提案を作る"}</button>
          </div>
        </form>
        {progress.length > 0 && <ol className="progress" aria-label="作成状況">{progress.map((item) => <li key={item}>{item}</li>)}</ol>}
        {error && <p className="error" role="alert">{error}</p>}
      </section>
      <section className="results" aria-live="polite" aria-labelledby="itinerary-title">
        <div className="section-heading"><p className="section-number">02</p><h2 id="itinerary-title">旅程</h2></div>
        {!plan && <p className="empty-state">入力すると、条件に合う候補を時刻順に表示します。</p>}
        {plan && <>
          <div className="plan-overview"><p>{plan.itinerary.summary}</p><strong>目安 {plan.itinerary.total_cost_yen.toLocaleString()} 円</strong></div>
          <div className="timeline">
            {plan.itinerary.items.map((item) => <article className="timeline-item" key={item.spot.id}>
              <time dateTime={item.start_at}>{formatDate(item.start_at)} {formatTime(item.start_at)}</time>
              <div className="timeline-content">
                <p className="travel">{item.kind === "meal" ? "食事" : "観光"}・移動目安: 徒歩 約{item.travel_minutes_by_mode.walk}分 / 車 約{item.travel_minutes_by_mode.car}分</p><h3>{item.spot.name}</h3><p>{item.spot.description}</p><p className="reason">{item.selection_reason}</p>
                <p className="source">出典: <a href={item.spot.source.url} target="_blank" rel="noreferrer">{item.spot.source.name}</a><span>{formatDate(item.spot.source.retrieved_at)}取得</span>{item.spot.source.needs_confirmation && <b>要確認</b>}</p>
              </div>
              <time className="end-time" dateTime={item.end_at}>{formatDate(item.end_at)} {formatTime(item.end_at)}まで</time>
            </article>)}
          </div>
          {(plan.missing_information.length > 0 || plan.itinerary.assumptions.length > 0) && <aside className="assumptions"><h3>提案時の前提</h3>{[...plan.missing_information, ...plan.itinerary.assumptions].map((item) => <p key={item}>{item}</p>)}</aside>}
          {plan.itinerary.alternatives.length > 0 && <section className="alternatives" aria-labelledby="alternative-title"><h3 id="alternative-title">入れ替え候補</h3>{plan.itinerary.alternatives.map((spot) => <p key={spot.id}>{spot.name} - {spot.description}</p>)}</section>}
          {plan.itinerary.excluded.length > 0 && <details className="excluded"><summary>候補から外した理由</summary>{plan.itinerary.excluded.map((spot) => <p key={spot.spot_id}>{spot.spot_name}: {spot.reason}</p>)}</details>}
          <section className="replan" aria-labelledby="replan-title">
            <h3 id="replan-title">条件を変えて再計画</h3>
            <div><input aria-label="再計画条件" value={replanMessage} onChange={(event) => setReplanMessage(event.target.value)} placeholder="例: 雨が降ってきました。屋内中心にしてください" /><button type="button" onClick={replan} disabled={loading || !replanMessage.trim()}>再計画する</button></div>
          </section>
        </>}
      </section>
    </main>
  );
}
