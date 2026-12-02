"""Explicit sample inputs. They are demonstrations, not live sensor data."""

from .models import DiagnosticInput, ScenarioSummary


_SCENARIOS: list[tuple[ScenarioSummary, DiagnosticInput]] = [
    (
        ScenarioSummary(
            id="single_sensor",
            title="단일 센서 미수신",
            description="같은 게이트웨이의 다른 센서는 정상 수신합니다.",
        ),
        DiagnosticInput.model_validate(
            {
                "site": "국내 건설 현장 A",
                "assets": [
                    {"id": "rain-a", "label": "강우량계 A", "kind": "sensor", "depends_on": ["gw-a"]},
                    {"id": "temp-a", "label": "온습도 센서 A", "kind": "sensor", "depends_on": ["gw-a"]},
                    {"id": "gw-a", "label": "게이트웨이 A", "kind": "gateway", "depends_on": ["router-a"], "status": "online"},
                    {"id": "router-a", "label": "라우터 A", "kind": "router", "status": "online"},
                ],
                "readings": [
                    {"sensor_id": "rain-a", "last_value": 0, "unit": "mm", "minutes_since_last_data": 72, "expected_interval_minutes": 10},
                    {"sensor_id": "temp-a", "last_value": 27.4, "unit": "°C", "minutes_since_last_data": 4, "expected_interval_minutes": 10},
                ],
            }
        ),
    ),
    (
        ScenarioSummary(
            id="shared_gateway",
            title="공통 게이트웨이 점검",
            description="같은 게이트웨이의 센서 두 대가 미수신이고 상위 라우터도 응답하지 않습니다.",
        ),
        DiagnosticInput.model_validate(
            {
                "site": "물류센터 B",
                "assets": [
                    {"id": "gas-b1", "label": "유해가스 센서 1", "kind": "sensor", "depends_on": ["gw-b"]},
                    {"id": "gas-b2", "label": "유증기 센서 2", "kind": "sensor", "depends_on": ["gw-b"]},
                    {"id": "gw-b", "label": "게이트웨이 B", "kind": "gateway", "depends_on": ["router-b"], "status": "unknown"},
                    {"id": "router-b", "label": "라우터 B", "kind": "router", "depends_on": ["broker-b"], "status": "offline"},
                    {"id": "broker-b", "label": "MQTT 브로커 B", "kind": "broker", "depends_on": ["server-b"], "status": "online"},
                    {"id": "server-b", "label": "수집 서버 B", "kind": "server", "depends_on": ["db-b"], "status": "online"},
                    {"id": "db-b", "label": "관측 DB B", "kind": "database", "status": "online"},
                ],
                "readings": [
                    {"sensor_id": "gas-b1", "last_value": 0.4, "unit": "ppm", "minutes_since_last_data": 68, "expected_interval_minutes": 10},
                    {"sensor_id": "gas-b2", "last_value": 0.2, "unit": "ppm", "minutes_since_last_data": 65, "expected_interval_minutes": 10},
                ],
            }
        ),
    ),
    (
        ScenarioSummary(
            id="philippines_sim",
            title="필리핀 현장 유심 사용량",
            description="여러 센서가 미수신이며 유심 잔량이 평소 하루 사용량보다 적습니다.",
        ),
        DiagnosticInput.model_validate(
            {
                "site": "필리핀 강우 관측 현장",
                "assets": [
                    {"id": "rain-ph", "label": "강우량계 PH", "kind": "sensor", "depends_on": ["gw-ph"]},
                    {"id": "temp-ph", "label": "온습도 센서 PH", "kind": "sensor", "depends_on": ["gw-ph"]},
                    {"id": "gw-ph", "label": "게이트웨이 PH", "kind": "gateway", "depends_on": ["router-ph"], "status": "unknown"},
                    {"id": "router-ph", "label": "셀룰러 라우터 PH", "kind": "router", "depends_on": ["sim-ph"], "status": "unknown"},
                    {"id": "sim-ph", "label": "현지 유심", "kind": "sim", "status": "unknown"},
                ],
                "readings": [
                    {"sensor_id": "rain-ph", "last_value": 0, "unit": "mm", "minutes_since_last_data": 90, "expected_interval_minutes": 10},
                    {"sensor_id": "temp-ph", "last_value": 29.1, "unit": "°C", "minutes_since_last_data": 83, "expected_interval_minutes": 10},
                ],
                "sim_usage": {"remaining_mb": 3, "average_daily_mb": 42, "source": "통신사 사용량 화면(샘플)"},
            }
        ),
    ),
    (
        ScenarioSummary(
            id="rainfall_zero",
            title="인근 비, 현장 측정값 0",
            description="인근에 비가 왔지만 현장 강우는 확인되지 않았고 데이터는 정상 수신합니다.",
        ),
        DiagnosticInput.model_validate(
            {
                "site": "필리핀 강우 관측 현장",
                "assets": [
                    {"id": "rain-c", "label": "강우량계 C", "kind": "sensor", "depends_on": ["gw-c"]},
                    {"id": "gw-c", "label": "게이트웨이 C", "kind": "gateway", "status": "online"},
                ],
                "readings": [
                    {"sensor_id": "rain-c", "last_value": 0, "unit": "mm", "minutes_since_last_data": 3, "expected_interval_minutes": 10},
                ],
                "rain_evidence": [
                    {"sensor_id": "rain-c", "nearby_rain_detected": True, "local_rain_confirmed": False, "source": "인근 관측소 및 현장 확인(샘플)"},
                ],
            }
        ),
    ),
    (
        ScenarioSummary(
            id="rainfall_local_confirmed",
            title="현장 강우 확인, 측정값 0",
            description="현장 강우가 별도로 확인되었지만 강우량계는 0을 전송합니다.",
        ),
        DiagnosticInput.model_validate(
            {
                "site": "국내 강우 관측 현장",
                "assets": [
                    {"id": "rain-d", "label": "강우량계 D", "kind": "sensor", "depends_on": ["gw-d"]},
                    {"id": "gw-d", "label": "게이트웨이 D", "kind": "gateway", "status": "online"},
                ],
                "readings": [
                    {"sensor_id": "rain-d", "last_value": 0, "unit": "mm", "minutes_since_last_data": 2, "expected_interval_minutes": 10},
                ],
                "rain_evidence": [
                    {"sensor_id": "rain-d", "nearby_rain_detected": True, "local_rain_confirmed": True, "source": "현장 육안 확인(샘플)"},
                ],
            }
        ),
    ),
]


SCENARIOS = {meta.id: (meta, data) for meta, data in _SCENARIOS}


def scenario_summaries() -> list[ScenarioSummary]:
    return [meta for meta, _ in _SCENARIOS]
