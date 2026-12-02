# IoT 가디언 — 센서 장애 진단 데모

센서 데이터가 끊기거나 이상해 보일 때, 장비 연결 관계와 관측 사실을 함께 살펴 **원인 후보, 영향 범위, 다음 점검 항목**을 제시하는 데모입니다. 센서 → 게이트웨이 → 네트워크/MQTT → 수집 서버의 관계를 규칙으로 표현하고, 판단에 사용한 사실과 규칙을 화면에서 확인할 수 있습니다.

## 현재 구현 범위

- **데모 데이터:** 아래 다섯 가지 재현 시나리오를 사용합니다. 화면의 장비 상태·진단은 실제 현장 데이터가 아닙니다.
- **추론:** FastAPI가 시나리오 사실을 PyreWire 규칙에 전달하고, 결과와 근거를 API로 제공합니다.
- **화면:** Next.js 대시보드가 시나리오, 진단 결과, 영향 범위와 근거를 보여줍니다.
- **질문 답변:** 현재는 추론 보고서의 근거를 조합하는 결정론적 기능입니다. 외부 LLM은 연결되어 있지 않습니다.
- **현장 연동:** PostgreSQL, MQTT, 통신사 유심 사용량 API 및 실제 센서 API는 연결 정보와 데이터 형식을 확인한 뒤 붙여야 합니다. 현장 진단으로 사용하기 전에는 운영자 검증이 필요합니다.

## 실행

Python과 Node.js가 설치된 환경에서 각각 별도 터미널로 실행합니다.

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

```bash
cd frontend
npm install
npm run dev
```

백엔드는 기본적으로 `http://localhost:8000`에서, 화면은 `http://localhost:3000`에서 열립니다. API 문서는 `http://localhost:8000/docs`에서 확인할 수 있습니다.

## 데모 시나리오

| ID | 상황 | 확인할 핵심 |
| --- | --- | --- |
| `single_sensor` | 센서 한 대만 미수신 | 개별 센서·전원·설치 상태와 공통 장비 상태 구분 |
| `shared_gateway` | 같은 게이트웨이의 여러 센서가 동시 미수신 | 공통 게이트웨이·네트워크 구간 우선 점검 |
| `philippines_sim` | 필리핀 강우량계 데이터 미수신 | 유심 잔량, 통신 품질, 전원 상태를 원인 후보로 검토 |
| `rainfall_zero` | 인근 비, 현장 측정값 `0` | `0`은 **값 미수신과 다름**. 현장 강우가 확인되지 않았으므로 해당 지점에 비가 오지 않았을 가능성 검토 |
| `rainfall_local_confirmed` | 현장 강우 확인, 측정값 `0` | 현장에서 비를 별도로 확인한 경우 집수구 막힘·물리적 가림 등을 점검 후보로 제시 |

## API 계약

| 요청 | 입력 | 응답의 주요 필드 |
| --- | --- | --- |
| `GET /api/scenarios` | 없음 | `scenarios`: `id`, `title`, `description` 목록 |
| `POST /api/diagnose` | `{"scenario_id":"shared_gateway"}` 또는 아래 `data` 직접 입력 | `scenario_id`, `scenario_title`, `summary`(`headline`, `detail`, `severity`), `facts`, `findings`, `impacts`, `rules` |
| `POST /api/ask` | `{"scenario_id":"shared_gateway","question":"무엇부터 점검하나요?"}` | 결정론적 근거 기반 `answer`, 참조한 `finding_ids`·`fact_ids`, 미확인 사항 `limitations` |

`POST /api/diagnose`에는 `scenario_id`와 `data` 중 **하나만** 보냅니다. 직접 입력 형식의 최소 예시는 다음과 같습니다.

```json
{
  "data": {
    "site": "현장 A",
    "assets": [
      {"id": "sensor-1", "label": "강우량계 1", "kind": "sensor", "depends_on": ["gateway-1"], "status": "unknown"},
      {"id": "gateway-1", "label": "게이트웨이 1", "kind": "gateway", "depends_on": [], "status": "online"}
    ],
    "readings": [
      {"sensor_id": "sensor-1", "last_value": 0, "unit": "mm", "minutes_since_last_data": 45, "expected_interval_minutes": 10}
    ]
  }
}
```

`assets.kind`는 `sensor`, `gateway`, `router`, `broker`, `server`, `database`, `sim`, `power` 중 하나이고, `status`는 `online`, `offline`, `unknown` 중 하나입니다. 필요하면 `data.sim_usage`에 `remaining_mb`, `average_daily_mb`, `source`를, `data.rain_evidence` 배열에 `sensor_id`, `nearby_rain_detected`, `local_rain_confirmed`, `source`를 추가할 수 있습니다. `POST /api/ask`는 현재 데모 시나리오 ID만 받으며, 현장 상태를 새로 조회하거나 미확인 원인을 확정하지 않습니다.

## 실제 데이터 연동 인수인계

1. **센서 데이터:** 센서 ID, 유형·단위, 측정 시각과 시간대, 수신 시각, 기대 송신 주기, 결측/`0` 구분 규칙 및 조회 권한을 확인합니다.
2. **장비 관계:** 센서–게이트웨이–라우터–MQTT 브로커–수집 서버의 연결표와 변경 이력을 확보합니다.
3. **통신·전원 상태:** 게이트웨이 heartbeat, MQTT 연결/수신 로그, 전원·배터리 상태, 현장 네트워크 장애 이력을 연결합니다.
4. **필리핀 유심:** 회선별 사용량·한도·조회 주기와 API 제공 여부를 확인합니다. 사용량 소진은 데이터 미수신의 후보이며, 단독으로 확정하지 않습니다.
5. **강우 판단:** 인근 관측소나 레이더·현장 기록의 가용 범위와 위치 차이를 확인합니다. 인근 강우만으로 해당 센서의 `0`을 고장으로 단정하지 않습니다.
6. **검증:** 실제 장애 사례를 익명화해 원인 후보, 영향 범위, 근거와 점검 순서를 운영자와 대조합니다. 오탐·미탐을 확인한 뒤 규칙을 조정합니다.

