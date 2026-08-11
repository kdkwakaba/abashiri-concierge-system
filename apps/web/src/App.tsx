import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import html2canvas from "html2canvas";
import { jsPDF } from "jspdf";

type Source = { name: string; url: string; retrieved_at: string };
type Spot = { id: string; name: string; description: string; source: Source };
type Item = {
  spot: Spot;
  start_at: string;
  end_at: string;
  travel_minutes: number;
  travel_minutes_by_mode: Partial<Record<"walk" | "car" | "transit" | "taxi", number>>;
  kind: "visit" | "meal";
  selection_reason: string;
};
type Plan = {
  request: Record<string, unknown>;
  itinerary: {
    items: Item[];
    alternatives: Item[];
    excluded: { spot_id: string; spot_name: string; reason: string }[];
    total_cost_yen: number;
    summary: string;
    assumptions: string[];
  };
  missing_information: string[];
  diff?: {
    added_spot_ids: string[];
    removed_spot_ids: string[];
    agent_recommendations: { agent: string; message: string }[];
  };
};

const example = "網走駅から出発します。16時半までに戻りたいです。車は使わず、海が見える場所と地元らしい食事を楽しみたいです。";
const apiBaseUrl = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const apiUrl = `${apiBaseUrl}/api/conversations/stream`;

function formatTime(value: string) {
  return new Intl.DateTimeFormat("ja-JP", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("ja-JP", { month: "short", day: "numeric" }).format(new Date(value));
}

function formatDateLabel(value: string) {
  return new Intl.DateTimeFormat("ja-JP", { month: "long", day: "numeric", weekday: "short" }).format(new Date(value));
}

function groupItemsByDate(items: Item[]) {
  return items.reduce<Record<string, Item[]>>((groups, item) => {
    const date = new Date(item.start_at).toDateString();
    groups[date] ??= [];
    groups[date].push(item);
    return groups;
  }, {});
}

function formatTravelModes(minutesByMode: Item["travel_minutes_by_mode"]) {
  const labels = { walk: "徒歩", car: "車", transit: "公共交通機関", taxi: "タクシー" };
  return Object.entries(minutesByMode)
    .map(([mode, minutes]) => `${labels[mode as keyof typeof labels]} 約${minutes}分`)
    .join(" / ");
}

function ItineraryItemCard({
  item,
  onSelectReplacement,
  selected,
}: {
  item: Item;
  onSelectReplacement?: () => void;
  selected?: boolean;
}) {
  return <article className="timeline-item">
    <time className="start-time" dateTime={item.start_at}>{formatTime(item.start_at)}</time>
    <div className="timeline-content">
      <p className="item-kind">{item.kind === "meal" ? "食事の時間" : "立ち寄り"}</p><h3>{item.spot.name}</h3><p>{item.spot.description}</p>{formatTravelModes(item.travel_minutes_by_mode) && <p className="travel">移動目安: {formatTravelModes(item.travel_minutes_by_mode)}</p>}<p className="reason">{item.selection_reason}</p>
      <p className="source">出典: <a href={item.spot.source.url} target="_blank" rel="noreferrer">{item.spot.source.name}</a><span>{formatDate(item.spot.source.retrieved_at)}取得</span></p>
      {onSelectReplacement && <button className="replacement-button" type="button" onClick={onSelectReplacement} aria-pressed={selected}>{selected ? "入れ替え候補に選択中" : "この候補に入れ替える"}</button>}
    </div>
    <time className="end-time" dateTime={item.end_at}>{formatTime(item.end_at)}まで</time>
  </article>;
}

function ThinkingPanel({ progress, isReplanning }: { progress: string[]; isReplanning: boolean }) {
  const steps = progress.length > 0 ? progress : ["ご希望を読み取り、旅の条件を整えています。"];
  return <section className="thinking-panel" aria-live="polite" aria-label="コンシェルジュの検討状況">
    <div className="current-ring" aria-hidden="true"><i /><i /><i /></div>
    <div><p className="eyebrow">ABASHIRI AI CONCIERGE</p><h2>コンシェルジュが{isReplanning ? "旅程を再検討中です" : "旅を検討中です"}</h2><p>{isReplanning ? "新しい条件と時間、移動、予算のバランスを確認しています。" : "海辺の時間を大切に、立ち寄る順番を組み立てています。"}</p></div>
    <ol className="thinking-steps">{steps.map((step, index) => <li key={`${step}-${index}`}><span>{String(index + 1).padStart(2, "0")}</span>{step}</li>)}</ol>
  </section>;
}

export function App() {
  const [message, setMessage] = useState("");
  const [progress, setProgress] = useState<string[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [isReplanning, setIsReplanning] = useState(false);
  const [replanMessage, setReplanMessage] = useState("");
  const [replacementSpotId, setReplacementSpotId] = useState<string | null>(null);
  const [resultVersion, setResultVersion] = useState(0);
  const [exporting, setExporting] = useState(false);
  const conversationRef = useRef<HTMLElement>(null);
  const resultsRef = useRef<HTMLElement>(null);
  const itineraryRef = useRef<HTMLDivElement>(null);

  function showPlan(nextPlan: Plan) {
    setPlan(nextPlan);
    setResultVersion((version) => version + 1);
  }

  useEffect(() => {
    if (!plan) return;
    const frame = window.requestAnimationFrame(() => {
      resultsRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
      document.getElementById("itinerary-title")?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [plan, resultVersion]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setPlan(null);
    setProgress([]);
    setIsReplanning(false);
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
        if (event === "event: itinerary") showPlan(JSON.parse(data.replace("data: ", "")) as Plan);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
    } finally {
      setLoading(false);
    }
  }

  async function replan() {
    if (!plan || (!replanMessage.trim() && !replacementSpotId)) return;
    setLoading(true);
    setIsReplanning(true);
    setError(null);
    setProgress(["新しいご希望を受け取りました。"]);
    try {
      const response = await fetch(apiUrl.replace("/stream", "/replan"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          request: plan.request,
          update_message: replanMessage.trim() || "入れ替え候補を反映してください",
          replacement_spot_id: replacementSpotId,
        }),
      });
      if (!response.ok) throw new Error("再計画の作成に失敗しました。");
      const result = (await response.json()) as Plan;
      showPlan(result);
      setProgress(["条件を更新し、制約を再検証しました。"]);
      setReplanMessage("");
      setReplacementSpotId(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
    } finally {
      setLoading(false);
      setIsReplanning(false);
    }
  }

  function useReplanSuggestion(suggestion: string) {
    setReplanMessage(suggestion);
  }

  function selectReplacement(item: Item) {
    setReplacementSpotId(item.spot.id);
    setReplanMessage(`「${item.spot.name}」に入れ替えてください`);
  }

  async function downloadItineraryPdf() {
    if (!itineraryRef.current || !plan) return;
    setExporting(true);
    try {
      const canvas = await html2canvas(itineraryRef.current, {
        backgroundColor: "#e8efec",
        scale: 2,
      });
      const pdf = new jsPDF({ orientation: "portrait", unit: "mm", format: "a4" });
      const pageWidth = pdf.internal.pageSize.getWidth();
      const pageHeight = pdf.internal.pageSize.getHeight();
      const imageHeight = (canvas.height * pageWidth) / canvas.width;
      const image = canvas.toDataURL("image/png");
      let remainingHeight = imageHeight;
      let position = 0;
      pdf.addImage(image, "PNG", 0, position, pageWidth, imageHeight);
      remainingHeight -= pageHeight;
      while (remainingHeight > 0) {
        position = remainingHeight - imageHeight;
        pdf.addPage();
        pdf.addImage(image, "PNG", 0, position, pageWidth, imageHeight);
        remainingHeight -= pageHeight;
      }
      pdf.save(`abashiri-itinerary-${plan.itinerary.items[0]?.start_at.slice(0, 10) ?? "trip"}.pdf`);
    } finally {
      setExporting(false);
    }
  }

  function startConversation() {
    conversationRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    document.getElementById("trip-message")?.focus({ preventScroll: true });
  }

  const groupedItems = plan ? Object.entries(groupItemsByDate(plan.itinerary.items)) : [];
  const itineraryStart = plan?.itinerary.items.at(0)?.start_at;
  const itineraryEnd = plan?.itinerary.items.at(-1)?.end_at;

  return (
    <main className="app-shell">
      <header className="masthead">
        <div className="masthead-copy">
          <p className="eyebrow">ABASHIRI CONCIERGE / OKHOTSK</p>
          <h1>海のそばで、<br />あなたの時間をほどく。</h1>
          <p>網走の空、海、季節の気配を読みながら。あなたの今に合う寄り道を、ひとつずつ整えます。</p>
          <button className="masthead-action" type="button" onClick={startConversation}><span>旅の相談をはじめる</span><b aria-hidden="true">-&gt;</b></button>
        </div>
        <div className="masthead-compass" aria-label="オホーツク海に面する網走の旅行案内"><span>43.97 N</span><strong>ABASHIRI</strong><span>144.27 E</span></div>
      </header>
      <section className="conversation" ref={conversationRef} aria-labelledby="request-title">
        <div className="section-heading"><p className="section-number">01</p><div><p className="eyebrow">TRAVEL NOTE</p><h2 id="request-title">今の旅のこと、聞かせてください。</h2></div></div>
        <form onSubmit={submit}>
          <div className={`prompt-sheet ${message ? "has-message" : ""}`}>
            <div className="prompt-sheet-header"><label htmlFor="trip-message">出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。</label><span>{message.length} / 500</span></div>
            <textarea id="trip-message" value={message} onChange={(event) => setMessage(event.target.value.slice(0, 500))} rows={5} placeholder={example} required />
            <span className="typing-caret" aria-hidden="true" />
          </div>
          <div className="form-footer">
            <p>営業時間、予算、移動時間を確かめながら、無理のない順番を提案します。</p>
            <button type="submit" disabled={loading}><span>AIに旅を相談する</span><b aria-hidden="true">-&gt;</b></button>
          </div>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </section>
      {loading && <div className="loading-overlay" role="status" aria-live="polite"><ThinkingPanel progress={progress} isReplanning={isReplanning} /></div>}
      {plan && <section className="results" ref={resultsRef} aria-live="polite" aria-labelledby="itinerary-title">
        <div className="section-heading"><p className="section-number">02</p><div><p className="eyebrow">YOUR ITINERARY</p><h2 id="itinerary-title">旅のしおり</h2></div></div>
        <div ref={itineraryRef} className="itinerary-print-area">
          <div className="plan-overview"><div><p className="eyebrow">ROUTE WINDOW</p><strong>{itineraryStart && formatDateLabel(itineraryStart)}</strong><p>{itineraryStart && formatTime(itineraryStart)} - {itineraryEnd && formatTime(itineraryEnd)} / {plan.itinerary.items.length} stops</p></div><div><p className="eyebrow">ESTIMATED COST</p><strong>{plan.itinerary.total_cost_yen.toLocaleString()} <small>JPY</small></strong><p>{plan.itinerary.summary}</p></div></div>
          {plan.diff && <aside className="replan-summary"><p className="eyebrow">REVIEW COMPLETE</p><h3>新しい条件で、旅程を見直しました。</h3>{plan.diff.agent_recommendations.map((recommendation) => <p key={recommendation.agent}>{recommendation.message}</p>)}<p className="change-count">追加 {plan.diff.added_spot_ids.length} 件 / 入れ替え {plan.diff.removed_spot_ids.length} 件</p></aside>}
          <div className="itinerary-days" key={resultVersion}>
            {groupedItems.map(([date, items]) => <section className="itinerary-day" key={date}><h3>{formatDateLabel(items[0].start_at)}</h3><div className="timeline">{items.map((item) => <ItineraryItemCard item={item} key={`${item.spot.id}-${item.start_at}`} />)}</div></section>)}
          </div>
          {(plan.missing_information.length > 0 || plan.itinerary.assumptions.length > 0) && <aside className="assumptions"><h3>提案時の前提</h3>{[...plan.missing_information, ...plan.itinerary.assumptions].map((item) => <p key={item}>{item}</p>)}</aside>}
        </div>
        {plan.itinerary.alternatives.length > 0 && <section className="alternatives" aria-labelledby="alternative-title"><p className="eyebrow">ALTERNATIVES</p><h3 id="alternative-title">入れ替え候補</h3><p>候補を選ぶと、次の見直しで旅程へ反映します。</p><div className="timeline">{plan.itinerary.alternatives.map((item) => <ItineraryItemCard item={item} key={item.spot.id} onSelectReplacement={() => selectReplacement(item)} selected={replacementSpotId === item.spot.id} />)}</div></section>}
        {plan.itinerary.excluded.length > 0 && <details className="excluded"><summary>候補から外した理由</summary>{plan.itinerary.excluded.map((spot) => <p key={spot.spot_id}>{spot.spot_name}: {spot.reason}</p>)}</details>}
        <section className="replan" aria-labelledby="replan-title">
            <p className="eyebrow">ADJUST THE ROUTE</p><h3 id="replan-title">旅の途中でも、予定は変えられます。</h3><p>空模様、食事、歩く距離。気になったことをひとこと添えてください。</p>
            <div className="suggestions"><button type="button" onClick={() => useReplanSuggestion("雨が降ってきました。屋内中心にしてください")}>雨なので屋内を中心に</button><button type="button" onClick={() => useReplanSuggestion("あまり歩けません。移動を短くしてください")}>歩く距離を短く</button><button type="button" onClick={() => useReplanSuggestion("海鮮以外の食事にしてください")}>食事の希望を変える</button></div>
            <div className="replan-input"><input aria-label="再計画条件" value={replanMessage} onChange={(event) => setReplanMessage(event.target.value)} placeholder="例: 風が強くなってきたので、景色は屋内から楽しみたいです" /><button type="button" onClick={replan} disabled={loading || (!replanMessage.trim() && !replacementSpotId)}><span>この条件で見直す</span><b aria-hidden="true">-&gt;</b></button></div>
        </section>
        <button className="pdf-download" type="button" onClick={downloadItineraryPdf} disabled={exporting} aria-label={exporting ? "PDFを作成中" : "PDFでダウンロード"}><span>{exporting ? "PDFを作成中" : "PDFでダウンロード"}</span><b aria-hidden="true">-&gt;</b></button>
      </section>
      }
    </main>
  );
}
