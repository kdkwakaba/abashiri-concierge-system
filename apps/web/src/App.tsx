import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import html2canvas from "html2canvas";
import { jsPDF } from "jspdf";
import {
  ABASHIRI_TRIVIA,
  CONVERSATION_STREAM_URL,
  DEFAULT_TRAVEL_MODES,
  DEFAULT_WALKING_LOAD,
  EXAMPLE_TRIP_REQUEST,
  INTEREST_OPTIONS,
  TRAVEL_MODE_OPTIONS,
  TRIVIA_REFRESH_INTERVAL_MS,
} from "./app-content";

type Source = { name: string; url: string; retrieved_at: string };
type Spot = { id: string; name: string; description: string; source: Source };
type Item = {
  spot: Spot;
  start_at: string;
  end_at: string;
  travel_minutes: number;
  travel_minutes_by_mode: Partial<Record<"walk" | "car" | "transit" | "taxi", number>>;
  kind: "visit" | "meal" | "return";
  selection_reason: string;
};
type Review = {
  attempts: number;
  rechecked_agents: string[];
  issues: { type: string; message: string; spot_id?: string }[];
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
  } | null;
  missing_information: string[];
  review?: Review;
  diff?: {
    added_spot_ids: string[];
    removed_spot_ids: string[];
    rescheduled_spot_ids?: string[];
    agent_recommendations: { agent: string; message: string }[];
  };
};


function randomTrivia() {
  return ABASHIRI_TRIVIA[Math.floor(Math.random() * ABASHIRI_TRIVIA.length)];
}

async function readConversationStream(
  response: Response,
  onEvent: (event: string, data: string) => void,
) {
  if (!response.body) throw new Error("旅程の応答を受信できませんでした。");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const [event, data] = block.split("\n");
      if (event?.startsWith("event: ") && data?.startsWith("data: ")) {
        onEvent(event, data.replace("data: ", ""));
      }
    }
    if (done) break;
  }
}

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
  const modeOrder = ["car", "walk", "transit", "taxi"] as const;
  return modeOrder
    .filter((mode) => minutesByMode[mode] !== undefined)
    .map((mode) => `${labels[mode]} 約${minutesByMode[mode]}分`)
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
      <p className="item-kind">{item.kind === "meal" ? "食事の時間" : item.kind === "return" ? "帰着" : "立ち寄り"}</p><h3>{item.spot.name}</h3><p>{item.spot.description}</p>{formatTravelModes(item.travel_minutes_by_mode) && <p className="travel">移動目安: {formatTravelModes(item.travel_minutes_by_mode)}</p>}<p className="reason">{item.selection_reason}</p>
      <p className="source">出典: <a href={item.spot.source.url} target="_blank" rel="noreferrer">{item.spot.source.name}</a><span>{formatDate(item.spot.source.retrieved_at)}取得</span></p>
      {onSelectReplacement && <button className="replacement-button" type="button" onClick={onSelectReplacement} aria-pressed={selected}>{selected ? "入れ替え候補に選択中" : "この候補に入れ替える"}</button>}
    </div>
    <time className="end-time" dateTime={item.end_at}>{formatTime(item.end_at)}まで</time>
  </article>;
}

function ThinkingPanel({ progress, isReplanning, trivia }: { progress: string[]; isReplanning: boolean; trivia: string }) {
  const steps = progress.length > 0 ? progress : ["ご希望を読み取り、旅の条件を整えています。"];
  return <section className="thinking-panel" aria-live="polite" aria-label="コンシェルジュの検討状況">
    <div className="current-ring" aria-hidden="true"><i /><i /><i /></div>
    <div><p className="eyebrow">ABASHIRI AI CONCIERGE</p><h2>コンシェルジュが{isReplanning ? "旅程を再検討中です" : "旅を検討中です"}</h2><p>{isReplanning ? "新しい条件と時間、移動、予算のバランスを確認しています。" : "海辺の時間を大切に、立ち寄る順番を組み立てています。"}</p><p className="trivia" key={trivia}><span>網走メモ</span>{trivia}</p></div>
    <ol className="thinking-steps">{steps.map((step, index) => <li key={`${step}-${index}`}><span>{String(index + 1).padStart(2, "0")}</span>{step}</li>)}</ol>
  </section>;
}

export function App() {
  const [message, setMessage] = useState("");
  const [startAt, setStartAt] = useState("");
  const [endAt, setEndAt] = useState("");
  const [adultCount, setAdultCount] = useState(1);
  const [childCount, setChildCount] = useState(0);
  const [budgetYen, setBudgetYen] = useState("");
  const [travelModes, setTravelModes] = useState<string[]>(DEFAULT_TRAVEL_MODES);
  const [interests, setInterests] = useState<string[]>([]);
  const [walkingLoad, setWalkingLoad] = useState(DEFAULT_WALKING_LOAD);
  const [preferIndoor, setPreferIndoor] = useState(false);
  const [progress, setProgress] = useState<string[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [isReplanning, setIsReplanning] = useState(false);
  const [replanMessage, setReplanMessage] = useState("");
  const [replacementSpotId, setReplacementSpotId] = useState<string | null>(null);
  const [resultVersion, setResultVersion] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [trivia, setTrivia] = useState(randomTrivia);
  const submissionIdRef = useRef(0);
  const conversationRef = useRef<HTMLElement>(null);
  const resultsRef = useRef<HTMLElement>(null);
  const itineraryRef = useRef<HTMLDivElement>(null);
  const replanRef = useRef<HTMLElement>(null);

  function scrollToReplan() {
    replanRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    replanRef.current?.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  }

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

  useEffect(() => {
    if (!loading) return;
    setTrivia(randomTrivia());
    const timer = window.setInterval(() => setTrivia(randomTrivia()), TRIVIA_REFRESH_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [loading]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (adultCount + childCount < 1) {
      setError("同行者は1人以上にしてください。");
      return;
    }
    if (endAt && startAt && endAt <= startAt) {
      setError("終了日時は開始日時より後にしてください。");
      return;
    }
    const submissionId = submissionIdRef.current + 1;
    submissionIdRef.current = submissionId;
    setLoading(true);
    setError(null);
    setPlan(null);
    setProgress([]);
    setIsReplanning(false);
    setReplanMessage("");
    setReplacementSpotId(null);
    try {
      const response = await fetch(CONVERSATION_STREAM_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          start_at: startAt || undefined,
          end_at: endAt || undefined,
          adult_count: adultCount,
          child_count: childCount,
          budget_yen: budgetYen ? Number(budgetYen) : undefined,
          travel_modes: travelModes,
          interests,
          walking_load: walkingLoad,
          prefer_indoor: preferIndoor,
        }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(detail?.detail ?? "旅程の作成に失敗しました。");
      }
      await readConversationStream(response, (event, data) => {
        if (submissionId !== submissionIdRef.current) return;
        if (event === "event: progress") setProgress((items) => [...items, data]);
        if (event === "event: itinerary") showPlan(JSON.parse(data) as Plan);
      });
    } catch (caught) {
      if (submissionId === submissionIdRef.current) setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
    } finally {
      if (submissionId === submissionIdRef.current) setLoading(false);
    }
  }

  async function replan() {
    if (!plan || (!replanMessage.trim() && !replacementSpotId)) return;
    const submissionId = submissionIdRef.current + 1;
    submissionIdRef.current = submissionId;
    const requestSnapshot = plan.request;
    const itinerarySnapshot = plan.itinerary;
    const updateMessageSnapshot = replanMessage.trim() || "入れ替え候補を反映してください";
    const replacementSpotIdSnapshot = replacementSpotId;
    setLoading(true);
    setIsReplanning(true);
    setError(null);
    setProgress(["新しいご希望を受け取りました。"]);
    try {
      const response = await fetch(CONVERSATION_STREAM_URL.replace("/stream", "/replan"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          request: requestSnapshot,
          update_message: updateMessageSnapshot,
          replacement_spot_id: replacementSpotIdSnapshot,
          previous_itinerary: itinerarySnapshot
            ? { ...itinerarySnapshot, excluded: [] }
            : undefined,
        }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(detail?.detail ?? "再計画の作成に失敗しました。");
      }
      const result = (await response.json()) as Plan;
      if (submissionId !== submissionIdRef.current) return;
      showPlan(result);
      setProgress(["条件を更新し、制約を再検証しました。"]);
      setReplanMessage("");
      setReplacementSpotId(null);
    } catch (caught) {
      if (submissionId === submissionIdRef.current) {
        setError(caught instanceof Error ? caught.message : "通信に失敗しました。");
      }
    } finally {
      if (submissionId === submissionIdRef.current) {
        setLoading(false);
        setIsReplanning(false);
      }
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
    if (!itineraryRef.current || !plan?.itinerary) return;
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
    document.getElementById("adult-count")?.focus({ preventScroll: true });
  }

  const groupedItems = plan?.itinerary ? Object.entries(groupItemsByDate(plan.itinerary.items)) : [];
  const itineraryStart = plan?.itinerary?.items.at(0)?.start_at;
  const itineraryEnd = plan?.itinerary?.items.at(-1)?.end_at;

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
            <div className="prompt-sheet-header"><p>旅の条件</p></div>
            <div className="intake-grid">
              <label>開始日時<input type="datetime-local" value={startAt} onChange={(event) => setStartAt(event.target.value)} /></label>
              <label>終了日時<input type="datetime-local" value={endAt} min={startAt || undefined} onChange={(event) => setEndAt(event.target.value)} /></label>
              <label>予算（円）<input type="number" min="0" step="500" value={budgetYen} onChange={(event) => setBudgetYen(event.target.value)} placeholder="未設定" /></label>
              <label>大人<input id="adult-count" type="number" min="0" max="20" value={adultCount} onChange={(event) => setAdultCount(Number(event.target.value))} /></label>
              <label>子ども<input type="number" min="0" max="20" value={childCount} onChange={(event) => setChildCount(Number(event.target.value))} /></label>
              <label>歩行負荷<select value={walkingLoad} onChange={(event) => setWalkingLoad(event.target.value)}><option value="short">短め</option><option value="standard">標準</option><option value="any">気にしない</option></select></label>
            </div>
            <fieldset><legend>移動手段</legend><div className="choice-row">{TRAVEL_MODE_OPTIONS.map((option) => <label key={option.value}><input type="checkbox" checked={travelModes.includes(option.value)} onChange={(event) => setTravelModes((current) => event.target.checked ? [...current, option.value] : current.filter((value) => value !== option.value))} />{option.label}</label>)}</div></fieldset>
            <fieldset><legend>興味</legend><div className="choice-row">{INTEREST_OPTIONS.map((option) => <label key={option.value}><input type="checkbox" checked={interests.includes(option.value)} onChange={(event) => setInterests((current) => event.target.checked ? [...current, option.value] : current.filter((value) => value !== option.value))} />{option.label}</label>)}</div></fieldset>
            <label className="indoor-choice"><input type="checkbox" checked={preferIndoor} onChange={(event) => setPreferIndoor(event.target.checked)} />屋内の立ち寄り先を優先する</label>
            <div className="memo-field"><div className="memo-field-header"><label htmlFor="trip-message">その他の希望・避けたいこと</label><span>{message.length} / 500</span></div><textarea id="trip-message" aria-label="出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。" value={message} onChange={(event) => setMessage(event.target.value.slice(0, 500))} rows={4} placeholder={EXAMPLE_TRIP_REQUEST} /></div>
          </div>
          <div className="form-footer">
            <p>営業時間、予算、移動時間を確かめながら、無理のない順番を提案します。</p>
            <button type="submit" disabled={loading}><span>旅を相談する</span><b aria-hidden="true">-&gt;</b></button>
          </div>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </section>
      {loading && <div className="loading-overlay" role="status" aria-live="polite"><ThinkingPanel progress={progress} isReplanning={isReplanning} trivia={trivia} /></div>}
      {plan && <section className="results" ref={resultsRef} aria-live="polite" aria-labelledby="itinerary-title">
        <div className="section-heading"><p className="section-number">02</p><div><p className="eyebrow">YOUR ITINERARY</p><h2 id="itinerary-title">旅のしおり</h2></div></div>
        {plan.itinerary ? <><div ref={itineraryRef} className="itinerary-print-area">
          <div className="plan-overview"><div><p className="eyebrow">ROUTE WINDOW</p><strong>{itineraryStart && formatDateLabel(itineraryStart)}</strong><p>{itineraryStart && formatTime(itineraryStart)} - {itineraryEnd && formatTime(itineraryEnd)} / {plan.itinerary.items.length} stops</p></div><div><p className="eyebrow">ESTIMATED COST</p><strong>{plan.itinerary.total_cost_yen.toLocaleString()} <small>JPY</small></strong><p>{plan.itinerary.summary}</p></div></div>
          {plan.diff && <aside className="replan-summary"><p className="eyebrow">REVIEW COMPLETE</p><h3>新しい条件で、旅程を見直しました。</h3>{plan.diff.agent_recommendations.map((recommendation) => <p key={recommendation.agent}>{recommendation.message}</p>)}<p className="change-count">追加 {plan.diff.added_spot_ids.length} 件 / 入れ替え {plan.diff.removed_spot_ids.length} 件 / 時刻変更 {plan.diff.rescheduled_spot_ids?.length ?? 0} 件</p></aside>}
          {plan.itinerary.items.length === 0 ? <p className="empty-state" role="status">条件に合う行程を作成できませんでした。移動手段、使える時間、または希望を変えてもう一度相談してください。</p> : <div className="itinerary-days" key={resultVersion}>
            {groupedItems.map(([date, items]) => <section className="itinerary-day" key={date}><h3>{formatDateLabel(items[0].start_at)}</h3><div className="timeline">{items.map((item) => <ItineraryItemCard item={item} key={`${item.spot.id}-${item.start_at}`} />)}</div></section>)}
          </div>}
          {(plan.missing_information.length > 0 || plan.itinerary.assumptions.length > 0) && <aside className="assumptions"><h3>提案時の前提</h3>{[...plan.missing_information, ...plan.itinerary.assumptions].map((item) => <p key={item}>{item}</p>)}</aside>}
          {plan.review?.issues && plan.review.issues.length > 0 && <aside className="assumptions review-notice"><h3>確認が必要な条件</h3>{plan.review.issues.map((issue, index) => <p key={`${issue.type}-${issue.spot_id ?? index}`}>{issue.message}</p>)}</aside>}
        </div>
        {plan.itinerary.alternatives.length > 0 && <section className="alternatives" aria-labelledby="alternative-title"><p className="eyebrow">ALTERNATIVES</p><h3 id="alternative-title">入れ替え候補</h3><p>候補を選ぶと、次の見直しで旅程へ反映します。</p><div className="timeline">{plan.itinerary.alternatives.map((item) => <ItineraryItemCard item={item} key={item.spot.id} onSelectReplacement={() => selectReplacement(item)} selected={replacementSpotId === item.spot.id} />)}</div></section>}
        {plan.itinerary.excluded.length > 0 && <details className="excluded"><summary>候補から外した理由</summary>{plan.itinerary.excluded.map((spot) => <p key={spot.spot_id}>{spot.spot_name}: {spot.reason}</p>)}</details>}
        <section className="replan" aria-labelledby="replan-title" ref={replanRef}>
            <p className="eyebrow">ADJUST THE ROUTE</p><h3 id="replan-title">旅の途中でも、予定は変えられます。</h3><p>空模様、食事、歩く距離。気になったことをひとこと添えてください。</p>
            <div className="suggestions"><button type="button" onClick={() => useReplanSuggestion("雨が降ってきました。屋内中心にしてください")}>雨なので屋内を中心に</button><button type="button" onClick={() => useReplanSuggestion("あまり歩けません。移動を短くしてください")}>歩く距離を短く</button><button type="button" onClick={() => useReplanSuggestion("海鮮以外の食事にしてください")}>食事の希望を変える</button></div>
            <div className="replan-input"><input aria-label="再計画条件" value={replanMessage} onChange={(event) => setReplanMessage(event.target.value)} placeholder="例: 風が強くなってきたので、景色は屋内から楽しみたいです" /><button type="button" onClick={replan} disabled={loading || (!replanMessage.trim() && !replacementSpotId)}><span>この条件で見直す</span><b aria-hidden="true">-&gt;</b></button></div>
        </section>
        <div className="plan-actions"><button className="adjust-route" type="button" onClick={scrollToReplan}><span>旅程を調整する</span><b aria-hidden="true">-&gt;</b></button><button className="pdf-download" type="button" onClick={downloadItineraryPdf} disabled={exporting} aria-label={exporting ? "PDFを作成中" : "PDFでダウンロード"}><span>{exporting ? "PDFを作成中" : "PDFでダウンロード"}</span><b aria-hidden="true">-&gt;</b></button></div>
        </> : <section className="review-result" role="status" aria-labelledby="review-result-title">
          <p className="eyebrow">REVIEW RESULT</p><h3 id="review-result-title">この条件では旅程を確定できませんでした。</h3>
          <p>営業時間、季節、食事、帰着時刻と移動の条件を再確認しました。条件を調整してもう一度見直せます。</p>
          {plan.review?.issues.map((issue, index) => <p className="review-issue" key={`${issue.type}-${issue.spot_id ?? index}`}>{issue.message}</p>)}
          {plan.missing_information.map((item) => <p className="review-issue" key={item}>{item}</p>)}
          {plan.review && <p className="review-attempts">再検討: {plan.review.attempts} 回</p>}
        </section>}
      </section>
      }
    </main>
  );
}
