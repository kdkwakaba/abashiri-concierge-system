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

const example = "網走駅から出発します。16時半までに戻りたいです。車は使わず、海が見える場所と地元らしい食事を楽しみたいです。";
const apiBaseUrl = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const apiUrl = `${apiBaseUrl}/api/conversations/stream`;
const travelModeOptions = [
  { value: "walk", label: "徒歩" },
  { value: "transit", label: "公共交通" },
  { value: "taxi", label: "タクシー" },
  { value: "car", label: "車" },
] as const;
const interestOptions = [
  { value: "view", label: "景色" },
  { value: "culture", label: "文化" },
  { value: "food", label: "グルメ" },
  { value: "unique experiences", label: "体験" },
  { value: "shopping", label: "買い物" },
] as const;
const ABASHIRI_TRIVIA = [
  "網走はオホーツク海に面し、冬には流氷が海岸近くまで訪れます。",
  "網走湖は四季で表情が変わり、冬にはワカサギ釣りでも親しまれます。",
  "オホーツク流氷館では、本物の流氷に触れられる体感展示があります。",
  "天都山からは網走湖、能取湖、オホーツク海を一望できます。",
  "博物館網走監獄は、歴史的な建物を移築・復原して公開する野外博物館です。",
  "モヨロ貝塚は、オホーツク文化を今に伝える国指定史跡です。",
  "能取岬は草原と断崖、灯台、水平線が広がる景勝地です。",
  "網走港は、流氷観光船おーろらの発着地として知られています。",
  "メルヘンの丘は、畑と木々がつくる農村風景の撮影地です。",
  "濤沸湖はラムサール条約湿地に登録されています。",
  "網走市立郷土博物館は、北海道でも特に古い博物館建築の一つです。",
  "北海道立北方民族博物館では、北方地域の暮らしと文化を紹介しています。",
  "網走市立美術館では、地域ゆかりの作品や企画展を楽しめます。",
  "道の駅 流氷街道網走は、港の景色と地元の品を楽しめる場所です。",
  "網走神社は市街地散策の途中に立ち寄りやすい歴史ある神社です。",
  "網走は冬の流氷だけでなく、夏の花畑や湖畔の風景も魅力です。",
  "フラワーガーデン はな・てんとは、天都山の山麓に広がる花畑です。",
  "網走の流氷は、主にロシア沿岸のアムール川周辺から流れてきます。",
  "流氷が見られる時期や接岸状況は、年ごとの海況で変わります。",
  "オホーツク海は、日本で流氷を観察できる代表的な海域です。",
  "網走周辺では、海、湖、湿地、丘陵と多様な景観を一日で巡れます。",
  "冬の網走では、防寒に加えて滑りにくい靴を用意すると歩きやすくなります。",
  "能取湖は秋のサンゴ草でも知られ、季節ごとに異なる景色が見られます。",
  "網走湖畔は、朝夕の光で湖面の色合いが変わります。",
  "網走には、先史時代から近代まで多層的な歴史を学べる施設があります。",
  "オホーツク文化は、海と深く結びついた北方の文化として知られています。",
  "網走監獄の歴史は、北海道開拓の歩みを知る手がかりの一つです。",
  "網走の海辺では、風が強い日ほど体感温度が下がりやすくなります。",
  "天都山の展望は、空気が澄む季節に遠くの山並みまで見渡せます。",
  "網走の海鮮は、季節によって楽しめる魚介が変わります。",
  "流氷観光船は、運航可否が天候や流氷の状況に左右されます。",
  "網走駅は、市街地と周辺観光を結ぶ旅の起点として便利です。",
  "網走では、屋内施設と海辺の景観を組み合わせると天候に対応しやすくなります。",
  "濤沸湖では、渡り鳥をはじめとする野鳥観察が楽しまれています。",
  "網走の夏は、朝夕に羽織りが必要になる日もあります。",
  "海沿いの景観地では、霧で見通しが変わることがあります。",
  "オホーツク流氷館の展望スペースからは、天都山周辺の眺めを楽しめます。",
  "網走港周辺は、港町らしい景色を短時間でも楽しみやすいエリアです。",
  "メルヘンの丘は、日没前後に柔らかな光が差すことがあります。",
  "網走市内の博物館は、雨や強風の日の観光先としても選びやすいです。",
  "網走の地名や文化には、アイヌ語に由来するものが数多くあります。",
  "冬のオホーツク海では、流氷の動きが風向きと海流の影響を受けます。",
  "網走湖は、網走川を通じてオホーツク海へつながっています。",
  "網走の観光では、出発前に施設の営業時間と運行情報を確かめるのが安心です。",
  "春から秋にかけては、網走周辺の湿地や湖畔で多様な草花を観察できます。",
  "網走の秋は、湖や丘の景色に落ち着いた色合いが加わります。",
  "冬の屋外観光では、手袋と首元を覆う防寒具があると快適です。",
  "網走の海と湖は近い距離にあり、同じ日に異なる水辺の景色を楽しめます。",
  "網走では、景観地の移動時間が天候や道路状況で変わることがあります。",
  "旅程に余白をつくると、網走らしい空や海の変化をゆっくり味わえます。",
] as const;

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
  const [travelModes, setTravelModes] = useState<string[]>(["walk", "transit"]);
  const [interests, setInterests] = useState<string[]>([]);
  const [walkingLoad, setWalkingLoad] = useState("standard");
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
    const timer = window.setInterval(() => setTrivia(randomTrivia()), 10_000);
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
      const response = await fetch(apiUrl, {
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
          previous_itinerary: plan.itinerary ?? undefined,
        }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(detail?.detail ?? "再計画の作成に失敗しました。");
      }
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
            <fieldset><legend>移動手段</legend><div className="choice-row">{travelModeOptions.map((option) => <label key={option.value}><input type="checkbox" checked={travelModes.includes(option.value)} onChange={(event) => setTravelModes((current) => event.target.checked ? [...current, option.value] : current.filter((value) => value !== option.value))} />{option.label}</label>)}</div></fieldset>
            <fieldset><legend>興味</legend><div className="choice-row">{interestOptions.map((option) => <label key={option.value}><input type="checkbox" checked={interests.includes(option.value)} onChange={(event) => setInterests((current) => event.target.checked ? [...current, option.value] : current.filter((value) => value !== option.value))} />{option.label}</label>)}</div></fieldset>
            <label className="indoor-choice"><input type="checkbox" checked={preferIndoor} onChange={(event) => setPreferIndoor(event.target.checked)} />屋内の立ち寄り先を優先する</label>
            <div className="memo-field"><div className="memo-field-header"><label htmlFor="trip-message">その他の希望・避けたいこと</label><span>{message.length} / 500</span></div><textarea id="trip-message" aria-label="出発地、使える時間、気になる景色や食事、移動のことを、ふだんの言葉で。" value={message} onChange={(event) => setMessage(event.target.value.slice(0, 500))} rows={4} placeholder={example} /></div>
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
        </div>
        {plan.itinerary.alternatives.length > 0 && <section className="alternatives" aria-labelledby="alternative-title"><p className="eyebrow">ALTERNATIVES</p><h3 id="alternative-title">入れ替え候補</h3><p>候補を選ぶと、次の見直しで旅程へ反映します。</p><div className="timeline">{plan.itinerary.alternatives.map((item) => <ItineraryItemCard item={item} key={item.spot.id} onSelectReplacement={() => selectReplacement(item)} selected={replacementSpotId === item.spot.id} />)}</div></section>}
        {plan.itinerary.excluded.length > 0 && <details className="excluded"><summary>候補から外した理由</summary>{plan.itinerary.excluded.map((spot) => <p key={spot.spot_id}>{spot.spot_name}: {spot.reason}</p>)}</details>}
        <section className="replan" aria-labelledby="replan-title">
            <p className="eyebrow">ADJUST THE ROUTE</p><h3 id="replan-title">旅の途中でも、予定は変えられます。</h3><p>空模様、食事、歩く距離。気になったことをひとこと添えてください。</p>
            <div className="suggestions"><button type="button" onClick={() => useReplanSuggestion("雨が降ってきました。屋内中心にしてください")}>雨なので屋内を中心に</button><button type="button" onClick={() => useReplanSuggestion("あまり歩けません。移動を短くしてください")}>歩く距離を短く</button><button type="button" onClick={() => useReplanSuggestion("海鮮以外の食事にしてください")}>食事の希望を変える</button></div>
            <div className="replan-input"><input aria-label="再計画条件" value={replanMessage} onChange={(event) => setReplanMessage(event.target.value)} placeholder="例: 風が強くなってきたので、景色は屋内から楽しみたいです" /><button type="button" onClick={replan} disabled={loading || (!replanMessage.trim() && !replacementSpotId)}><span>この条件で見直す</span><b aria-hidden="true">-&gt;</b></button></div>
        </section>
        <button className="pdf-download" type="button" onClick={downloadItineraryPdf} disabled={exporting} aria-label={exporting ? "PDFを作成中" : "PDFでダウンロード"}><span>{exporting ? "PDFを作成中" : "PDFでダウンロード"}</span><b aria-hidden="true">-&gt;</b></button>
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
