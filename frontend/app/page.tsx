"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BookOpenText,
  Check,
  ChevronRight,
  CloudRain,
  CircleHelp,
  Command,
  Database,
  GitBranch,
  Info,
  Layers3,
  LoaderCircle,
  MessageSquareText,
  Network,
  Radio,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";

type Scenario = { id: string; title: string; description: string };
type Fact = { id: string; label: string; value: string; source: string };
type Candidate = { label: string; status: string };
type Finding = {
  id: string;
  title: string;
  status: string;
  severity: string;
  cause_candidates: Candidate[];
  evidence_ids: string[];
  unknowns: string[];
  checks: string[];
  rule_ids: string[];
};
type Impact = { asset_id: string; asset_label: string; cause_asset_id: string; cause_asset_label?: string; relationship: string };
type Rule = { id: string; description: string };
type Diagnosis = {
  scenario_id: string;
  scenario_title: string;
  summary: { headline: string; detail: string; severity: string };
  facts: Fact[];
  findings: Finding[];
  impacts: Impact[];
  rules: Rule[];
};
type AskResponse = {
  scenario_id: string;
  question: string;
  answer: string;
  finding_ids: string[];
  fact_ids: string[];
  limitations: string[];
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8001").replace(/\/$/, "");

const scenarioIcons: Record<string, typeof Activity> = {
  single_sensor: Radio,
  shared_gateway: Network,
  philippines_sim: Database,
  rainfall_zero: Activity,
  rainfall_local_confirmed: CloudRain,
};

function severityText(value: string) {
  const labels: Record<string, string> = {
    critical: "긴급",
    high: "높음",
    medium: "주의",
    moderate: "주의",
    warning: "주의",
    low: "낮음",
    info: "정보",
    normal: "정상",
  };
  return labels[value.toLowerCase()] || value || "분석";
}

function statusText(value: string) {
  const labels: Record<string, string> = {
    confirmed: "확인됨",
    supported: "근거 있음",
    likely: "가능성 높음",
    candidate: "원인 후보",
    possible: "가능성 있음",
    suspected: "의심",
    unknown: "확인 필요",
    unverified: "확인 필요",
    ruled_out: "배제됨",
    not_supported: "근거 부족",
    impact_only: "영향 범위",
    warning: "주의",
  };
  return labels[value.toLowerCase()] || value.replaceAll("_", " ") || "분석 중";
}

function relationshipText(value: string) {
  const labels: Record<string, string> = {
    dependency_impact: "의존성 영향",
    direct_dependency: "직접 의존",
    indirect_dependency: "간접 의존",
    shared_dependency: "공통 의존",
    connected_to: "연결됨",
  };
  return labels[value.toLowerCase()] || "연결 관계";
}

function toneFor(value: string) {
  const normalized = value.toLowerCase();
  if (["critical", "high", "confirmed", "likely"].includes(normalized)) return "danger";
  if (["medium", "moderate", "warning", "candidate", "possible", "suspected", "supported"].includes(normalized)) return "warning";
  if (["low", "normal", "ruled_out", "not_supported"].includes(normalized)) return "calm";
  return "neutral";
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let detail = "";
    try {
      const data = await response.json();
      detail = typeof data.detail === "string" ? data.detail : "";
    } catch {
      // The status message below remains useful if the response is not JSON.
    }
    throw new Error(detail || `서버 응답 오류 (${response.status})`);
  }
  return response.json() as Promise<T>;
}

function EmptyPanel({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="empty-panel">
      <div className="empty-icon"><Layers3 size={22} strokeWidth={1.7} /></div>
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  );
}

function LoadingPanel() {
  return (
    <div className="loading-panel" role="status" aria-live="polite">
      <LoaderCircle size={28} className="spin" />
      <strong>진단 중입니다</strong>
      <span>입력 사실과 규칙을 대조하고 있습니다.</span>
    </div>
  );
}

export default function Dashboard() {
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [diagnosisState, setDiagnosisState] = useState<{ key: string; data?: Diagnosis; error?: string } | null>(null);
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [question, setQuestion] = useState("");
  const [loadingScenarios, setLoadingScenarios] = useState(true);
  const [pendingAsk, setPendingAsk] = useState<number | null>(null);
  const [scenarioError, setScenarioError] = useState("");
  const [askError, setAskError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const activeScenarioId = useRef("");
  const askSequence = useRef(0);
  const askController = useRef<AbortController | null>(null);

  useEffect(() => { activeScenarioId.current = selectedId; }, [selectedId]);
  useEffect(() => () => { askController.current?.abort(); }, []);

  useEffect(() => {
    let active = true;
    requestJson<{ scenarios: Scenario[] }>("/api/scenarios")
      .then((data) => {
        if (!active) return;
        const items = Array.isArray(data.scenarios) ? data.scenarios : [];
        setScenarios(items);
        setSelectedId((current) => current || items[0]?.id || "");
        setScenarioError(items.length ? "" : "진단 시나리오가 없습니다.");
      })
      .catch((error: Error) => {
        if (active) setScenarioError(`시나리오를 불러오지 못했습니다. ${error.message}`);
      })
      .finally(() => { if (active) setLoadingScenarios(false); });
    return () => { active = false; };
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    const requestKey = `${selectedId}:${refreshKey}`;
    requestJson<Diagnosis>("/api/diagnose", {
      method: "POST",
      body: JSON.stringify({ scenario_id: selectedId }),
      signal: controller.signal,
    })
      .then((data) => setDiagnosisState({ key: requestKey, data }))
      .catch((error: Error) => {
        if (error.name !== "AbortError") setDiagnosisState({ key: requestKey, error: `진단을 완료하지 못했습니다. ${error.message}` });
      });
    return () => controller.abort();
  }, [selectedId, refreshKey]);

  const currentRequestKey = `${selectedId}:${refreshKey}`;
  const diagnosis = diagnosisState?.key === currentRequestKey ? diagnosisState.data || null : null;
  const diagnosisError = diagnosisState?.key === currentRequestKey ? diagnosisState.error || "" : "";
  const diagnosing = Boolean(selectedId) && diagnosisState?.key !== currentRequestKey;
  const asking = pendingAsk !== null;
  const selectedScenario = scenarios.find((scenario) => scenario.id === selectedId);
  const engineLabel = scenarioError || diagnosisError ? "연결 확인 필요" : diagnosis ? "분석 준비됨" : "연결 확인 중";
  const factMap = useMemo(() => new Map((diagnosis?.facts || []).map((fact) => [fact.id, fact])), [diagnosis]);
  const ruleMap = useMemo(() => new Map((diagnosis?.rules || []).map((rule) => [rule.id, rule])), [diagnosis]);
  const assetMap = useMemo(() => new Map((diagnosis?.impacts || []).map((impact) => [impact.asset_id, impact.asset_label])), [diagnosis]);

  function selectScenario(id: string) {
    askSequence.current += 1;
    askController.current?.abort();
    askController.current = null;
    setPendingAsk(null);
    activeScenarioId.current = id;
    setSelectedId(id);
    setQuestion("");
    setAnswer(null);
    setAskError("");
  }

  function refresh() {
    askSequence.current += 1;
    askController.current?.abort();
    askController.current = null;
    setPendingAsk(null);
    setAnswer(null);
    setAskError("");
    setRefreshKey((value) => value + 1);
  }

  function updateQuestion(value: string) {
    askSequence.current += 1;
    setQuestion(value);
    setAnswer(null);
    setAskError("");
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!selectedId || !trimmed || asking) return;
    const requestSequence = ++askSequence.current;
    const controller = new AbortController();
    askController.current = controller;
    setPendingAsk(requestSequence);
    setAskError("");
    setAnswer(null);
    try {
      const result = await requestJson<AskResponse>("/api/ask", {
        method: "POST",
        body: JSON.stringify({ scenario_id: selectedId, question: trimmed }),
        signal: controller.signal,
      });
      if (askSequence.current === requestSequence && activeScenarioId.current === result.scenario_id) setAnswer(result);
    } catch (error) {
      if (askSequence.current === requestSequence && !(error instanceof Error && error.name === "AbortError")) {
        setAskError(error instanceof Error ? error.message : "Codex CLI 답변을 가져오지 못했습니다.");
      }
    } finally {
      if (askController.current === controller) askController.current = null;
      setPendingAsk((current) => current === requestSequence ? null : current);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Activity size={24} strokeWidth={2.2} /></div>
          <div><strong>IoT Guardian</strong><span>WIRELOG DIAGNOSTIC LAB</span></div>
        </div>

        <div className="sidebar-section-label">WORKSPACE <span>01</span></div>
        <div className="sidebar-main-link"><Command size={17} /> 장애 진단 <span className="sidebar-main-dot" /></div>

        <div className="scenario-header">
          <div><span className="eyebrow">시나리오 라이브러리</span><h2>어떤 상황을 분석할까요?</h2></div>
          <span className="scenario-count">{scenarios.length.toString().padStart(2, "0")}</span>
        </div>

        <nav className="scenario-list" aria-label="진단 시나리오">
          {loadingScenarios && <div className="sidebar-loading"><LoaderCircle size={17} className="spin" /> 시나리오 불러오는 중</div>}
          {!loadingScenarios && scenarios.map((scenario, index) => {
            const Icon = scenarioIcons[scenario.id] || Activity;
            const active = selectedId === scenario.id;
            return (
              <button
                type="button"
                key={scenario.id}
                className={`scenario-item ${active ? "active" : ""}`}
                aria-current={active ? "page" : undefined}
                onClick={() => selectScenario(scenario.id)}
              >
                <span className="scenario-icon"><Icon size={18} strokeWidth={1.9} /></span>
                <span className="scenario-copy"><small>CASE {String(index + 1).padStart(2, "0")}</small><strong>{scenario.title}</strong></span>
                <ChevronRight size={16} className="scenario-chevron" />
              </button>
            );
          })}
        </nav>

        {scenarioError && <div className="sidebar-error"><AlertCircle size={16} />{scenarioError}</div>}

        <div className="sidebar-footer">
          <div className="engine-card"><div className="engine-icon"><GitBranch size={18} /></div><div><strong>{engineLabel}</strong><span>입력 사실 · 규칙 · 근거</span></div><span className={`pulse-dot ${scenarioError || diagnosisError ? "offline" : diagnosis ? "" : "pending"}`} /></div>
          <p>이 화면은 시나리오 진단용입니다.<br />현장 장비의 실시간 상태를 표시하지 않습니다.</p>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span>운영 워크스페이스</span><ChevronRight size={14} /><strong>장애 진단</strong></div>
          <div className="topbar-right"><span className="demo-pill"><span /> 시나리오 모드</span><div className="avatar" aria-hidden="true">IG</div></div>
        </header>

        <div className="content-wrap">
          <section className="page-heading">
            <div><div className="heading-kicker"><span className="kicker-line" /> SENSOR INTELLIGENCE</div><h1>센서 장애 진단</h1><p>관측된 사실과 적용된 규칙을 함께 확인하고, 다음 점검 순서를 결정하세요.</p></div>
            <button className="refresh-button" type="button" onClick={refresh} disabled={loadingScenarios || diagnosing}>
              <RefreshCw size={17} className={loadingScenarios || diagnosing ? "spin" : ""} /> 다시 분석
            </button>
          </section>

          <section className="hero-card" aria-label="선택한 진단 시나리오">
            <div className="hero-grid" aria-hidden="true" />
            <div className="hero-main">
              <div className="hero-overline"><span className="hero-live" /> 현재 선택된 시나리오</div>
              <h2>{selectedScenario?.title || (loadingScenarios ? "시나리오를 불러오는 중" : "시나리오를 선택하세요")}</h2>
              <p>{selectedScenario?.description || "왼쪽 목록에서 분석할 상황을 선택하면 진단 결과가 나타납니다."}</p>
              <div className="hero-tags"><span><Radio size={14} /> 센서 수신</span><span><GitBranch size={14} /> 규칙 추론</span><span><ShieldCheck size={14} /> 근거 확인</span></div>
            </div>
            <div className="hero-orbit" aria-hidden="true"><div className="orbit orbit-outer" /><div className="orbit orbit-inner" /><div className="orbit-core"><Activity size={36} /></div><span className="orbit-node orbit-node-a" /><span className="orbit-node orbit-node-b" /><span className="orbit-node orbit-node-c" /></div>
          </section>

          {diagnosisError && <div className="inline-error" role="alert"><AlertCircle size={18} /><span>{diagnosisError}</span><button type="button" onClick={refresh}>재시도</button></div>}

          {diagnosing ? <LoadingPanel /> : diagnosis ? <>
            <section className="metrics-grid" aria-label="진단 개요">
              <div className="metric-card"><div className="metric-icon mint"><Activity size={21} /></div><div><small>진단 항목</small><strong>{diagnosis.findings.length.toString().padStart(2, "0")}</strong><span>추론 결과</span></div></div>
              <div className="metric-card"><div className="metric-icon blue"><BookOpenText size={21} /></div><div><small>확인된 사실</small><strong>{diagnosis.facts.length.toString().padStart(2, "0")}</strong><span>분석 근거</span></div></div>
              <div className="metric-card"><div className="metric-icon peach"><Network size={21} /></div><div><small>영향 관계</small><strong>{diagnosis.impacts.length.toString().padStart(2, "0")}</strong><span>연결된 자산</span></div></div>
            </section>

            <section className="summary-card">
              <div className="summary-icon"><Sparkles size={22} /></div>
              <div className="summary-body"><div className="section-mini-title">진단 요약 <span className={`badge ${toneFor(diagnosis.summary.severity)}`}>{severityText(diagnosis.summary.severity)}</span></div><h2>{diagnosis.summary.headline}</h2><p>{diagnosis.summary.detail}</p></div>
              <div className="summary-stamp"><Check size={17} /> 규칙 기반 분석</div>
            </section>

            <div className="section-heading"><div><span className="section-number">01</span><div><h2>진단 결과</h2><p>원인 후보와 판단 근거를 분리해 보여줍니다.</p></div></div><span className="section-count">{diagnosis.findings.length}개 항목</span></div>
            {diagnosis.findings.length ? <div className="finding-grid">
              {diagnosis.findings.map((finding, index) => (
                <article className="finding-card" key={finding.id}>
                  <div className="finding-top"><div className="finding-index">{String(index + 1).padStart(2, "0")}</div><div className="finding-badges"><span className={`badge ${toneFor(finding.status)}`}>{statusText(finding.status)}</span><span className={`badge subtle ${toneFor(finding.severity)}`}>{severityText(finding.severity)}</span></div></div>
                  <h3>{finding.title}</h3>
                  <div className="finding-group"><div className="group-label"><CircleHelp size={15} /> 원인 후보</div><div className="cause-list">{finding.cause_candidates.length ? finding.cause_candidates.map((candidate, candidateIndex) => <div className="cause-row" key={`${candidate.label}-${candidateIndex}`}><span className="cause-bullet" /><strong>{candidate.label}</strong><span>{statusText(candidate.status)}</span></div>) : <span className="muted-text">제시된 원인 후보가 없습니다.</span>}</div></div>
                  <div className="finding-group"><div className="group-label"><BookOpenText size={15} /> 판단 근거</div><div className="evidence-list">{finding.evidence_ids.length ? finding.evidence_ids.map((id) => { const fact = factMap.get(id); return <div className="evidence-item" key={id}><span className="evidence-check"><Check size={12} /></span><div><strong>{fact?.label || id}</strong><span>{fact?.value || "관련 사실"}</span></div></div>; }) : <span className="muted-text">연결된 관측 근거가 없습니다.</span>}</div></div>
                  {!!finding.unknowns.length && <div className="finding-group unknown-group"><div className="group-label"><Info size={15} /> 아직 확인할 점</div><ul>{finding.unknowns.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul></div>}
                  {!!finding.checks.length && <div className="finding-group checks-group"><div className="group-label"><Wrench size={15} /> 다음 점검</div><ol>{finding.checks.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ol></div>}
                  <div className="finding-rules">{finding.rule_ids.map((id) => <span key={id} title={ruleMap.get(id)?.description || id}>{id}</span>)}</div>
                </article>
              ))}
            </div> : <EmptyPanel title="진단 결과가 없습니다" detail="이 시나리오에 적용된 진단 규칙이 없습니다." />}

            <div className="lower-grid">
              <section className="panel impact-panel"><div className="panel-heading"><div className="panel-icon purple"><Network size={19} /></div><div><h2>영향 범위</h2><p>장비 간 연결에 따른 잠재적 영향</p></div><span className="panel-count">{diagnosis.impacts.length}</span></div>
                {diagnosis.impacts.length ? <div className="impact-list">{diagnosis.impacts.map((impact, index) => <div className="impact-row" key={`${impact.asset_id}-${index}`}><div className="impact-track"><span className="impact-node" />{index < diagnosis.impacts.length - 1 && <span className="impact-line" />}</div><div className="impact-content"><strong>{impact.asset_label}</strong><div className="impact-meta"><span>상위 자산: {impact.cause_asset_label || assetMap.get(impact.cause_asset_id) || "연결된 장비"}</span><span className="impact-relation">{relationshipText(impact.relationship)}</span></div></div></div>)}</div> : <EmptyPanel title="표시할 영향 관계가 없습니다" detail="영향 범위는 확인된 연결 정보가 있을 때 표시됩니다." />}
                <div className="panel-note"><Info size={15} /> 영향 관계는 원인 확정을 뜻하지 않습니다.</div>
              </section>
              <section className="panel facts-panel"><div className="panel-heading"><div className="panel-icon cyan"><Database size={19} /></div><div><h2>입력 사실</h2><p>이번 진단에 사용된 관측 정보</p></div><span className="panel-count">{diagnosis.facts.length}</span></div>
                {diagnosis.facts.length ? <div className="fact-list">{diagnosis.facts.map((fact) => <div className="fact-row" key={fact.id}><div><span>{fact.label}</span><strong>{fact.value}</strong></div><small>{fact.source}</small></div>)}</div> : <EmptyPanel title="입력 사실이 없습니다" detail="진단에 사용할 관측 정보를 확인해 주세요." />}
              </section>
            </div>

            <section className="ask-panel"><div className="ask-intro"><div className="ask-symbol"><MessageSquareText size={24} /></div><div><div className="ask-eyebrow">CODEX CLI ASSISTANT</div><h2>진단 근거를 질문하세요</h2><p>Codex CLI가 현재 샘플 시나리오의 사실과 규칙을 참고해 답합니다.</p></div></div>
              <div className="ask-note"><Info size={14} /><span>샘플 데이터 전용입니다. 입력한 질문과 샘플 진단 내용은 Codex CLI를 통해 전송될 수 있습니다. 회사 데이터는 입력하지 마세요.</span></div>
              <form id="ask-form" className="ask-form" onSubmit={ask} aria-busy={asking}><label className="sr-only" htmlFor="question">진단에 관해 질문하기</label><input id="question" value={question} onChange={(event) => updateQuestion(event.target.value)} placeholder="예: 왜 통신 장애를 먼저 의심하나요?" disabled={asking} /><button type="submit" aria-label={asking ? "Codex CLI 답변 작성 중" : "질문하기"} disabled={!question.trim() || asking}>{asking ? <LoaderCircle size={18} className="spin" /> : <Send size={18} />}<span>{asking ? "답변 중" : "질문하기"}</span></button></form>
              {asking && <div className="ask-progress" role="status" aria-live="polite"><LoaderCircle size={14} className="spin" /> Codex CLI가 샘플 진단을 확인하고 답변을 작성하고 있습니다.</div>}
              <div className="suggestion-row"><span>이런 질문을 해보세요</span>{["가장 먼저 확인할 것은?", "아직 모르는 정보는?"].map((prompt) => <button type="button" key={prompt} onClick={() => updateQuestion(prompt)} disabled={asking}>{prompt}<ArrowRight size={13} /></button>)}</div>
              {askError && <div className="ask-error" role="alert"><AlertCircle size={15} /><span>Codex CLI 답변 실패: {askError} 로컬 CLI 상태를 확인한 뒤 다시 시도해 주세요.</span><button type="submit" form="ask-form" disabled={!question.trim()}>재시도</button></div>}
              {answer && <div className="answer-card" aria-live="polite"><div className="answer-heading"><div className="answer-avatar"><Sparkles size={16} /></div><strong>Codex CLI 답변</strong></div><p>{answer.answer}</p><div className="answer-references">{answer.finding_ids.map((id) => <span key={id}><GitBranch size={12} /> {diagnosis.findings.find((finding) => finding.id === id)?.title || id}</span>)}{answer.fact_ids.map((id) => <span key={id}><BookOpenText size={12} /> {factMap.get(id)?.label || id}</span>)}</div>{!!answer.limitations.length && <div className="answer-limitations"><Info size={15} /><div>{answer.limitations.map((item, index) => <p key={index}>{item}</p>)}</div></div>}</div>}
            </section>

            <footer className="page-footer"><span><ShieldCheck size={15} /> 판단은 입력된 사실과 공개된 규칙에 한정됩니다.</span><span>IoT Guardian · Wirelog Diagnostic Lab</span></footer>
          </> : !diagnosisError && !loadingScenarios && <EmptyPanel title="진단을 기다리고 있습니다" detail="왼쪽에서 시나리오를 선택하세요." />}
        </div>
      </main>
    </div>
  );
}
