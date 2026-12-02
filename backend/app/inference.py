"""Evidence-first diagnosis with Wirelog for relational inferences.

The rule engine derives shared paths and dependency impact. Python handles
numeric freshness and SIM thresholds before facts enter the rule engine.
Neither a shared path nor an impact relation proves a root cause.
"""

from __future__ import annotations

from pyrewire import EasySession

from .models import (
    AskResponse,
    CauseCandidate,
    DiagnoseResponse,
    DiagnosticInput,
    Fact,
    Finding,
    Impact,
    RuleDescription,
    Summary,
)


WIRELOG_RULES = """
.decl depends_on(child: symbol, parent: symbol)
.decl observed_down(asset: symbol)
.decl missing(sensor: symbol)
.decl attached(sensor: symbol, gateway: symbol)
.decl impacted(asset: symbol, cause: symbol)
.decl shared_missing_gateway(gateway: symbol)
impacted(X, C) :- depends_on(X, C), observed_down(C).
impacted(X, C) :- depends_on(X, P), impacted(P, C).
shared_missing_gateway(G) :- missing(S1), missing(S2), attached(S1, G), attached(S2, G), S1 != S2.
"""

RULE_DESCRIPTIONS = {
    "R-STATUS-01": "장비의 미응답 상태가 직접 입력되면 관측 사실로 기록한다. 미응답의 원인은 별도 점검이 필요하다.",
    "R-FRESH-01": "마지막 수신 후 경과 시간이 기대 수신 간격의 3배를 넘으면 미수신으로 분류한다. 값 0과 미수신은 다르다.",
    "R-SHARED-01": "같은 게이트웨이에 연결된 서로 다른 센서 2대 이상이 미수신이면 공통 경로를 점검 후보로 올린다.",
    "R-SINGLE-01": "단일 센서만 미수신이면 해당 센서와 개별 연결 구간을 우선 점검하되 원인은 확정하지 않는다.",
    "R-SIM-01": "유심 잔량이 평균 하루 사용량 이하이면 소진 위험을 표시한다. 데이터 미수신도 있을 때만 통신 중단의 원인 후보로 올린다.",
    "R-RAIN-01": "현장 강우가 확인되지 않은 상태에서 인근 강우와 측정값 0만으로 센서 장애를 판단하지 않는다.",
    "R-RAIN-02": "현장 강우가 별도로 확인되고 신선한 측정값이 0이면 집수구 막힘·덮임 등을 점검 후보로 올린다.",
    "R-IMPACT-01": "관측상 미응답인 장비에 직접·간접 의존하는 장비를 영향 대상으로 추론한다. 영향은 원인 확정이 아니다.",
}


def _number(value: float) -> str:
    return f"{value:g}"


class _Facts:
    def __init__(self, source: str) -> None:
        self.items: list[Fact] = []
        self.source = source

    def add(self, label: str, value: str, source: str | None = None) -> str:
        fact_id = f"F{len(self.items) + 1:03d}"
        self.items.append(Fact(id=fact_id, label=label, value=value, source=source or self.source))
        return fact_id


def diagnose(data: DiagnosticInput, scenario_id: str, scenario_title: str, *, demo: bool) -> DiagnoseResponse:
    source = "샘플 데이터" if demo else "요청 입력"
    facts = _Facts(source)
    assets = {asset.id: asset for asset in data.assets}
    readings = {reading.sensor_id: reading for reading in data.readings}
    missing_ids: set[str] = set()
    age_facts: dict[str, str] = {}
    value_facts: dict[str, str] = {}
    status_facts: dict[str, str] = {}
    rain_facts: dict[str, list[str]] = {}

    facts.add("현장", data.site)
    for asset in data.assets:
        if asset.status != "unknown":
            status_facts[asset.id] = facts.add(f"{asset.label} 상태", "미응답" if asset.status == "offline" else "정상 응답")

    for reading in data.readings:
        asset = assets[reading.sensor_id]
        if reading.minutes_since_last_data is None:
            age_facts[reading.sensor_id] = facts.add(f"{asset.label} 수신 시각", "확인되지 않음")
        else:
            age = reading.minutes_since_last_data
            expected = reading.expected_interval_minutes
            age_facts[reading.sensor_id] = facts.add(
                f"{asset.label} 마지막 수신",
                f"{_number(age)}분 전 (기대 간격 {_number(expected)}분)",
            )
            if age > 3 * expected:
                missing_ids.add(reading.sensor_id)
        if reading.last_value is not None:
            suffix = f" {reading.unit}" if reading.unit else ""
            stale_note = " (미수신 이전 값)" if reading.sensor_id in missing_ids else ""
            value_facts[reading.sensor_id] = facts.add(
                f"{asset.label} 마지막으로 관측된 값", f"{_number(reading.last_value)}{suffix}{stale_note}"
            )

    sim_fact_ids: list[str] = []
    if data.sim_usage is not None:
        sim = data.sim_usage
        sim_fact_ids.append(facts.add("유심 데이터 잔량", f"{_number(sim.remaining_mb)} MB", sim.source))
        sim_fact_ids.append(facts.add("평균 하루 데이터 사용량", f"{_number(sim.average_daily_mb)} MB", sim.source))
        if sim.average_daily_mb > 0:
            days_remaining = sim.remaining_mb / sim.average_daily_mb
            sim_fact_ids.append(
                facts.add(
                    "평균 사용량 기준 잔여 일수 추정",
                    f"약 {days_remaining:.2f}일 (잔량 ÷ 하루 평균; 사용량 조회 시각 미제공)",
                    "계산값",
                )
            )

    for evidence in data.rain_evidence:
        ids: list[str] = []
        label = assets[evidence.sensor_id].label
        if evidence.nearby_rain_detected is not None:
            ids.append(facts.add(f"{label} 인근 강우", "관측됨" if evidence.nearby_rain_detected else "관측되지 않음", evidence.source))
        if evidence.local_rain_confirmed is not None:
            ids.append(facts.add(f"{label} 현장 강우", "확인됨" if evidence.local_rain_confirmed else "확인되지 않음", evidence.source))
        rain_facts[evidence.sensor_id] = ids

    with EasySession(WIRELOG_RULES) as session:
        for asset in data.assets:
            for parent in dict.fromkeys(asset.depends_on):
                session.insert("depends_on", [asset.id, parent])
                if asset.kind == "sensor" and assets[parent].kind == "gateway":
                    session.insert("attached", [asset.id, parent])
            if asset.status == "offline":
                session.insert("observed_down", [asset.id])
        for sensor_id in sorted(missing_ids):
            session.insert("missing", [sensor_id])
        impacted_pairs = sorted(session.snapshot("impacted"))
        shared_gateways = sorted(gateway for (gateway,) in session.snapshot("shared_missing_gateway"))

    impacts = [
        Impact(
            asset_id=asset_id,
            asset_label=assets[asset_id].label,
            cause_asset_id=cause_id,
            cause_asset_label=assets[cause_id].label,
        )
        for asset_id, cause_id in impacted_pairs
        if asset_id != cause_id
    ]
    findings: list[Finding] = []
    used_rules: list[str] = []

    def add_finding(finding: Finding) -> None:
        findings.append(finding)
        for rule_id in finding.rule_ids:
            if rule_id not in used_rules:
                used_rules.append(rule_id)

    if data.sim_usage is not None and data.sim_usage.average_daily_mb > 0:
        sim = data.sim_usage
        if sim.remaining_mb <= sim.average_daily_mb:
            affected = sorted(missing_ids)
            remaining_text = "소진" if sim.remaining_mb == 0 else "부족 또는 소진 임박"
            add_finding(
                Finding(
                    id="D-SIM",
                    title=f"유심 데이터 {remaining_text}",
                    status="candidate" if affected else "informational",
                    severity="warning",
                    cause_candidates=[CauseCandidate(label="유심 데이터 소진에 따른 통신 중단", status="candidate")] if affected else [],
                    evidence_ids=sim_fact_ids + [age_facts[sensor_id] for sensor_id in affected],
                    unknowns=["실제 통신 차단 여부", "현장 전원·이동통신망 상태"],
                    checks=["통신사 화면에서 잔여량과 갱신 시각 확인", "라우터의 데이터 연결·신호·전원 상태 확인", "필요하면 데이터 충전 후 수신 재확인"],
                    rule_ids=["R-SIM-01", "R-FRESH-01"] if affected else ["R-SIM-01"],
                )
            )

    for gateway_id in shared_gateways:
        gateway = assets[gateway_id]
        upstream_down_ids = sorted(
            cause_id for asset_id, cause_id in impacted_pairs if asset_id == gateway_id
        )
        affected = sorted(
            sensor_id
            for sensor_id in missing_ids
            if gateway_id in assets[sensor_id].depends_on
        )
        evidence_ids = [age_facts[sensor_id] for sensor_id in affected]
        if gateway_id in status_facts:
            evidence_ids.append(status_facts[gateway_id])
        evidence_ids.extend(status_facts[cause_id] for cause_id in upstream_down_ids if cause_id in status_facts)
        upstream_candidates = [
            CauseCandidate(label=f"{assets[cause_id].label} 미응답에 따른 수집 경로 중단", status="candidate")
            for cause_id in upstream_down_ids
        ]
        add_finding(
            Finding(
                id=f"D-SHARED-{gateway_id}",
                title=f"{gateway.label} 경로에서 여러 센서 미수신",
                status="confirmed",
                severity="critical" if gateway.status == "offline" or upstream_down_ids else "warning",
                cause_candidates=upstream_candidates + [
                    CauseCandidate(label=f"{gateway.label} 전원·장비 문제", status="candidate"),
                    CauseCandidate(label="상위 라우터 또는 통신망 문제", status="candidate"),
                ],
                evidence_ids=evidence_ids,
                unknowns=["미응답 장비의 직접 원인", "센서 미수신에 기여한 다른 원인"],
                checks=["라우터·네트워크 연결 확인", f"{gateway.label} 전원과 상태 LED 확인", "센서별 마지막 수신 시각 비교"],
                rule_ids=["R-FRESH-01", "R-SHARED-01"],
            )
        )

    for sensor_id in sorted(missing_ids):
        sensor = assets[sensor_id]
        if any(gateway in sensor.depends_on for gateway in shared_gateways):
            continue
        add_finding(
            Finding(
                id=f"D-SINGLE-{sensor_id}",
                title=f"{sensor.label} 단독 미수신",
                status="confirmed",
                severity="warning",
                cause_candidates=[
                    CauseCandidate(label=f"{sensor.label} 전원·장비 문제", status="candidate"),
                    CauseCandidate(label="개별 케이블·무선 연결 문제", status="candidate"),
                ],
                evidence_ids=[age_facts[sensor_id]],
                unknowns=["센서 전원 상태", "개별 연결 구간 상태"],
                checks=[f"{sensor.label} 전원과 케이블 확인", "같은 게이트웨이의 다른 센서 수신 상태 비교", "센서 장치 로그 확인"],
                rule_ids=["R-FRESH-01", "R-SINGLE-01"],
            )
        )

    for evidence in data.rain_evidence:
        sensor_id = evidence.sensor_id
        reading = readings.get(sensor_id)
        if reading is None or reading.last_value != 0 or sensor_id in missing_ids:
            continue
        if reading.minutes_since_last_data is None:
            continue
        label = assets[sensor_id].label
        common_evidence = [value_facts[sensor_id], age_facts[sensor_id], *rain_facts[sensor_id]]
        if evidence.local_rain_confirmed is True:
            add_finding(
                Finding(
                    id=f"D-RAIN-LOCAL-{sensor_id}",
                    title=f"{label}: 현장 강우 확인 후 측정값 0",
                    status="candidate",
                    severity="warning",
                    cause_candidates=[
                        CauseCandidate(label="집수구 막힘·덮임", status="candidate"),
                        CauseCandidate(label="강우량계 기계부 또는 교정 문제", status="candidate"),
                    ],
                    evidence_ids=common_evidence,
                    unknowns=["현장 강우의 정확한 강도와 지속 시간", "강우량계 집수구·기계부 상태"],
                    checks=["강우량계 상부의 이물질·덮임 확인", "집수구와 전도통 동작 점검", "현장 강우 기록과 측정 시각 비교"],
                    rule_ids=["R-RAIN-02"],
                )
            )
        elif evidence.nearby_rain_detected is True:
            add_finding(
                Finding(
                    id=f"D-RAIN-NEARBY-{sensor_id}",
                    title=f"{label}: 인근 강우만으로는 장애 판단 불가",
                    status="informational",
                    severity="info",
                    cause_candidates=[],
                    evidence_ids=common_evidence,
                    unknowns=["해당 센서 위치에 실제로 비가 왔는지"],
                    checks=["현장 강우 여부를 독립적으로 확인", "강우 구름의 이동 경로와 관측 시각 비교"],
                    rule_ids=["R-RAIN-01"],
                )
            )

    referenced_facts = {fact_id for finding in findings for fact_id in finding.evidence_ids}
    for asset in data.assets:
        if asset.status != "offline" or status_facts[asset.id] in referenced_facts:
            continue
        add_finding(
            Finding(
                id=f"D-STATUS-{asset.id}",
                title=f"{asset.label} 미응답 관측",
                status="confirmed",
                severity="warning",
                cause_candidates=[],
                evidence_ids=[status_facts[asset.id]],
                unknowns=["장비 미응답의 직접 원인"],
                checks=[f"{asset.label} 전원과 통신 연결 확인", "장비 로그와 마지막 정상 응답 시각 확인"],
                rule_ids=["R-STATUS-01"],
            )
        )

    if impacts:
        used_rules.append("R-IMPACT-01")

    if findings:
        severity_rank = {"info": 0, "warning": 1, "critical": 2}
        lead = max(findings, key=lambda item: severity_rank[item.severity])
        summary = Summary(
            headline=lead.title,
            detail=(
                f"{data.site}의 제공된 관측값에서 {len(findings)}개 판단 항목을 만들었습니다. "
                "원인 후보는 확정 장애와 분리해 표시합니다."
            ),
            severity=lead.severity,
        )
    elif impacts:
        summary = Summary(
            headline="관측된 장비 미응답의 영향 범위",
            detail="장비 의존성으로 영향 대상은 계산했지만 장애 원인은 추가 점검이 필요합니다.",
            severity="warning",
        )
    else:
        summary = Summary(
            headline="제공된 데이터에서 확인된 이상 징후 없음",
            detail="값 0은 정상 수신값일 수 있습니다. 수신 지연이나 현장 강우 확인 등 추가 근거가 있어야 장애를 판단합니다.",
            severity="info",
        )

    return DiagnoseResponse(
        scenario_id=scenario_id,
        scenario_title=scenario_title,
        summary=summary,
        facts=facts.items,
        findings=findings,
        impacts=impacts,
        rules=[RuleDescription(id=rule_id, description=RULE_DESCRIPTIONS[rule_id]) for rule_id in used_rules],
    )


def answer_question(report: DiagnoseResponse, question: str) -> AskResponse:
    """Answer only from the report. This deliberately uses no external LLM."""
    query = question.casefold()
    unknown_intent = any(term in query for term in ("모르는", "미확인", "확인되지", "unknown"))
    check_intent = any(term in query for term in ("먼저", "우선", "점검", "확인할"))
    if any(term in query for term in ("영향", "범위", "impact")):
        if report.impacts:
            details = ", ".join(f"{item.asset_label}({item.asset_id})" for item in report.impacts)
            answer = f"관측상 미응답 장비의 의존성 영향 대상으로 {details}을(를) 계산했습니다. 이는 원인 확정이 아닙니다."
        else:
            answer = "현재 제공된 장비 상태에서 확정적으로 계산된 의존성 영향 대상은 없습니다. 미수신 센서가 있어도 장비 자체의 장애로 단정할 수는 없습니다."
        selected: list[Finding] = []
    else:
        if any(term in query for term in ("유심", "sim", "데이터량", "잔량")):
            selected = [finding for finding in report.findings if finding.id == "D-SIM"]
        elif any(term in query for term in ("강우", "비가", "비는", "빗", "0", "rain")):
            selected = [finding for finding in report.findings if finding.id.startswith("D-RAIN")]
        elif any(term in query for term in ("게이트웨이", "공통", "gateway")):
            selected = [finding for finding in report.findings if finding.id.startswith("D-SHARED")]
        else:
            selected = [finding for finding in report.findings if finding.severity != "info"] or report.findings

        if (
            not selected
            and any(term in query for term in ("미수신", "장애", "원인", "왜"))
            and not any(term in query for term in ("유심", "sim", "데이터량", "잔량"))
        ):
            selected = [finding for finding in report.findings if finding.severity != "info"]

        if not selected:
            answer = f"{report.summary.headline}. 질문과 직접 연결되는 추가 근거는 현재 입력에 없습니다."
        else:
            fact_by_id = {fact.id: fact for fact in report.facts}
            parts: list[str] = []
            for finding in selected[:2]:
                evidence = "; ".join(
                    f"{fact_by_id[fact_id].label}: {fact_by_id[fact_id].value}"
                    for fact_id in finding.evidence_ids
                    if fact_id in fact_by_id
                )
                part = f"{finding.title}. 근거: {evidence}."
                if unknown_intent:
                    part += f" 미확인 정보: {'; '.join(finding.unknowns)}."
                elif check_intent:
                    if finding.checks:
                        part += f" 먼저 점검: {finding.checks[0]}."
                elif finding.cause_candidates:
                    candidates = ", ".join(candidate.label for candidate in finding.cause_candidates)
                    part += f" 원인 후보: {candidates}."
                if not unknown_intent and not check_intent and finding.checks:
                    part += f" 우선 점검: {finding.checks[0]}."
                parts.append(part)
            answer = " ".join(parts)

    return AskResponse(
        scenario_id=report.scenario_id,
        question=question,
        answer=answer,
        finding_ids=[finding.id for finding in selected],
        fact_ids=list(dict.fromkeys(fact_id for finding in selected for fact_id in finding.evidence_ids)),
        limitations=["제공된 관측값과 명시된 규칙에 따른 설명입니다. 현장 원인 확정에는 추가 점검이 필요합니다."],
    )
