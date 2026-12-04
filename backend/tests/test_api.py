import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import codex_cli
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


def test_ask_uses_codex_cli_only_with_mock_report_and_validates_evidence(monkeypatch) -> None:
    monkeypatch.delenv("CODEX_CLI_PATH", raising=False)
    monkeypatch.setattr(codex_cli.shutil, "which", lambda name: "/usr/local/bin/codex")
    expected = report("philippines_sim")
    fact_ids = expected["findings"][0]["evidence_ids"]

    def fake_run(command, **kwargs):
        assert command[:2] == ["/usr/local/bin/codex", "exec"]
        assert "--ephemeral" in command
        assert command[command.index("--sandbox") + 1] == "read-only"
        assert "--output-schema" in command
        assert kwargs["cwd"] == Path(command[command.index("-C") + 1])
        assert "필리핀" in kwargs["input"]
        assert "직접 입력 현장" not in kwargs["input"]
        assert kwargs["timeout"] == codex_cli.CLI_TIMEOUT_SECONDS
        Path(command[command.index("-o") + 1]).write_text(
            json.dumps({
                "answer": "유심 잔량이 부족하지만 통신 중단의 원인 후보입니다.",
                "finding_ids": ["D-SIM"],
                "fact_ids": fact_ids,
                "limitations": ["통신망 상태 미확인"],
            }),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(codex_cli.subprocess, "run", fake_run)
    response = client.post("/api/ask", json={"scenario_id": "philippines_sim", "question": "유심 잔량이 원인인가요?"})
    assert response.status_code == 200
    answer = response.json()
    assert answer["finding_ids"] == ["D-SIM"]
    assert answer["fact_ids"] == fact_ids
    assert "후보" in answer["answer"]
    assert "현장 점검" in answer["limitations"][-1]
    assert client.post("/api/ask", json={"scenario_id": "unknown", "question": "왜?"}).status_code == 404


def test_ask_rejects_unknown_cli_evidence_without_exposing_output(monkeypatch) -> None:
    monkeypatch.delenv("CODEX_CLI_PATH", raising=False)
    monkeypatch.setattr(codex_cli.shutil, "which", lambda name: "/usr/local/bin/codex")

    def fake_run(command, **kwargs):
        Path(command[command.index("-o") + 1]).write_text(
            json.dumps({"answer": "잘못된 근거", "finding_ids": ["made-up"], "fact_ids": [], "limitations": []}),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(codex_cli.subprocess, "run", fake_run)
    response = client.post("/api/ask", json={"scenario_id": "shared_gateway", "question": "왜?"})
    assert response.status_code == 502
    assert "made-up" not in response.text


def test_ask_cli_unavailable_and_timeout_are_controlled(monkeypatch) -> None:
    monkeypatch.delenv("CODEX_CLI_PATH", raising=False)
    monkeypatch.setattr(codex_cli.shutil, "which", lambda name: None)
    response = client.post("/api/ask", json={"scenario_id": "single_sensor", "question": "왜?"})
    assert response.status_code == 503
    assert "Codex CLI" in response.json()["detail"]

    monkeypatch.setattr(codex_cli.shutil, "which", lambda name: "/usr/local/bin/codex")

    def fake_timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(codex_cli.subprocess, "run", fake_timeout)
    response = client.post("/api/ask", json={"scenario_id": "single_sensor", "question": "왜?"})
    assert response.status_code == 504
