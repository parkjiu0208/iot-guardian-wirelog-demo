from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def report(scenario_id: str) -> dict:
    response = client.post("/api/diagnose", json={"scenario_id": scenario_id})
    assert response.status_code == 200, response.text
    return response.json()


def test_scenarios_and_health() -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    scenarios = client.get("/api/scenarios").json()["scenarios"]
    assert {item["id"] for item in scenarios} == {
        "single_sensor",
        "shared_gateway",
        "philippines_sim",
        "rainfall_zero",
        "rainfall_local_confirmed",
    }


def test_zero_before_data_gap_is_not_treated_as_live_zero() -> None:
    result = report("single_sensor")
    assert result["summary"]["severity"] == "warning"
    assert [finding["id"] for finding in result["findings"]] == ["D-SINGLE-rain-a"]
    assert not result["impacts"]  # A stale reading does not prove the device is down.
    assert any("미수신 이전 값" in fact["value"] for fact in result["facts"])


def test_shared_path_and_transitive_impact_are_not_proven_root_cause() -> None:
    result = report("shared_gateway")
    affected = {(item["asset_id"], item["cause_asset_id"]) for item in result["impacts"]}
    assert {("gw-b", "router-b"), ("gas-b1", "router-b"), ("gas-b2", "router-b")} <= affected
    assert all(item["cause_asset_label"] == "라우터 B" for item in result["impacts"])
    finding = result["findings"][0]
    assert finding["id"] == "D-SHARED-gw-b"
    assert finding["status"] == "confirmed"  # The *pattern* is observed.
    assert all(candidate["status"] == "candidate" for candidate in finding["cause_candidates"])
    assert any("라우터 B 상태" == fact["label"] for fact in result["facts"])
    assert "R-IMPACT-01" in {rule["id"] for rule in result["rules"]}


def test_sim_risk_uses_remaining_over_daily_use_without_claiming_cause() -> None:
    result = report("philippines_sim")
    sim = next(finding for finding in result["findings"] if finding["id"] == "D-SIM")
    assert sim["status"] == "candidate"
    assert all(candidate["status"] == "candidate" for candidate in sim["cause_candidates"])
    assert any("0.07일" in fact["value"] and "시각 미제공" in fact["value"] for fact in result["facts"])
    assert result["impacts"] == []  # No device was observed offline.


def test_nearby_rain_alone_does_not_produce_fault_candidate() -> None:
    result = report("rainfall_zero")
    assert result["summary"]["severity"] == "info"
    assert len(result["findings"]) == 1
    assert result["findings"][0]["id"] == "D-RAIN-NEARBY-rain-c"
    assert result["findings"][0]["cause_candidates"] == []


def test_confirmed_local_rain_only_suggests_obstruction() -> None:
    result = report("rainfall_local_confirmed")
    finding = result["findings"][0]
    assert finding["id"] == "D-RAIN-LOCAL-rain-d"
    assert finding["status"] == "candidate"
    assert any("막힘" in candidate["label"] for candidate in finding["cause_candidates"])


RAW_INPUT = {
    "site": "직접 입력 현장",
    "assets": [
        {"id": "rain-1", "label": "강우량계 1", "kind": "sensor", "depends_on": ["gw-1"]},
        {"id": "gw-1", "label": "게이트웨이 1", "kind": "gateway", "status": "online"},
    ],
    "readings": [
        {"sensor_id": "rain-1", "last_value": 0, "unit": "mm", "minutes_since_last_data": 2, "expected_interval_minutes": 10}
    ],
    "rain_evidence": [
        {"sensor_id": "rain-1", "nearby_rain_detected": True, "local_rain_confirmed": False}
    ],
}


def test_raw_input_and_validation_errors() -> None:
    response = client.post("/api/diagnose", json={"data": RAW_INPUT})
    assert response.status_code == 200
    assert response.json()["scenario_id"] == "custom"
    assert response.json()["findings"][0]["cause_candidates"] == []

    invalid = {**RAW_INPUT, "assets": [{"id": "rain-1", "label": "강우량계 1", "kind": "sensor", "depends_on": ["missing-gw"]}]}
    response = client.post("/api/diagnose", json={"data": invalid})
    assert response.status_code == 422
    assert "unknown asset" in response.text
    assert client.post("/api/diagnose", json={}).status_code == 422
    assert client.post("/api/diagnose", json={"scenario_id": "single_sensor", "data": RAW_INPUT}).status_code == 422
    assert client.post("/api/diagnose", json={"scenario_id": "no-such-scenario"}).status_code == 404


def test_observed_offline_asset_is_reported_without_guessing_root_cause() -> None:
    raw = {
        "site": "장비 상태만 있는 현장",
        "assets": [{"id": "gateway-1", "label": "게이트웨이", "kind": "gateway", "status": "offline"}],
    }
    response = client.post("/api/diagnose", json={"data": raw})
    assert response.status_code == 200
    result = response.json()
    assert result["summary"]["severity"] == "warning"
    assert result["findings"][0]["id"] == "D-STATUS-gateway-1"
    assert result["findings"][0]["cause_candidates"] == []


def test_ask_is_grounded_in_returned_evidence() -> None:
    result = report("philippines_sim")
    answer_response = client.post("/api/ask", json={"scenario_id": "philippines_sim", "question": "유심 잔량이 원인인가요?"})
    assert answer_response.status_code == 200
    answer = answer_response.json()
    assert answer["finding_ids"] == ["D-SIM"]
    assert set(answer["fact_ids"]) <= {fact["id"] for fact in result["facts"]}
    assert "원인 후보" in answer["answer"]
    assert answer["limitations"]

    impact_response = client.post("/api/ask", json={"scenario_id": "shared_gateway", "question": "영향 범위는?"})
    assert impact_response.status_code == 200
    assert "원인 확정이 아닙니다" in impact_response.json()["answer"]

    missing_rain = client.post("/api/ask", json={"scenario_id": "single_sensor", "question": "강우량계가 왜 미수신인가요?"})
    assert missing_rain.status_code == 200
    assert missing_rain.json()["finding_ids"] == ["D-SINGLE-rain-a"]

    equipment_check = client.post("/api/ask", json={"scenario_id": "shared_gateway", "question": "어떤 장비부터 점검하나요?"})
    assert equipment_check.status_code == 200
    assert equipment_check.json()["finding_ids"] == ["D-SHARED-gw-b"]
    assert "먼저 점검: 라우터·네트워크 연결 확인" in equipment_check.json()["answer"]
    assert set(equipment_check.json()["fact_ids"]) <= {fact["id"] for fact in report("shared_gateway")["facts"]}

    unknowns = client.post("/api/ask", json={"scenario_id": "shared_gateway", "question": "아직 모르는 정보는?"})
    assert unknowns.status_code == 200
    assert unknowns.json()["finding_ids"] == ["D-SHARED-gw-b"]
    assert "미확인 정보: 미응답 장비의 직접 원인" in unknowns.json()["answer"]
    assert unknowns.json()["limitations"]
