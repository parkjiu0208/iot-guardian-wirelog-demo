# IoT 가디언 — 센서 장애 진단 데모

센서 데이터가 끊기거나 이상해 보일 때, 장비 연결 관계와 관측 사실을 함께 살펴 **원인 후보, 영향 범위, 다음 점검 항목**을 제시하는 데모입니다. 센서 → 게이트웨이 → 네트워크/MQTT → 수집 서버의 관계를 규칙으로 표현하고, 판단에 사용한 사실과 규칙을 화면에서 확인할 수 있습니다.

## 현재 구현 범위

- **데모 데이터:** 아래 다섯 가지 재현 시나리오를 사용합니다. 화면의 장비 상태·진단은 실제 현장 데이터가 아닙니다.
- **추론:** FastAPI가 시나리오 사실을 PyreWire 규칙에 전달하고, 결과와 근거를 API로 제공합니다.
- **화면:** Next.js 대시보드가 시나리오, 진단 결과, 영향 범위와 근거를 보여줍니다.
- **질문 답변:** 백엔드가 선택한 샘플 시나리오의 진단 보고서와 질문을 Codex CLI에 전달합니다. CLI는 LLM으로 설명문과 참조한 사실·판단 ID를 만듭니다. 진단 결과 자체는 규칙 엔진이 결정합니다.
- **데이터 범위:** 화면은 아래 다섯 가지 샘플만 사용합니다. 사내 API, PostgreSQL, MQTT, 통신사 API와 연결하지 않습니다.

## 데이터 경계

이 프로젝트에는 **회사 데이터를 입력하거나 올리지 마세요.** 화면의 장비·센서 값은 모두 샘플입니다. 질문에 입력한 문장과 선택한 샘플 진단 보고서는 Codex CLI를 통해 모델 서비스로 전송될 수 있습니다. 질문에도 회사명, 현장명, 장비 ID, 실측값 등 비공개 정보를 넣지 마세요.

`POST /api/diagnose`의 직접 JSON 입력은 합성 테스트 데이터를 위한 로컬 API로 남겨 두었습니다. `POST /api/ask`는 등록된 다섯 샘플 시나리오 ID만 받으며, 직접 JSON 입력을 Codex CLI에 넘기는 경로는 없습니다.

## 실행

Python, Node.js, 로그인된 Codex CLI가 필요합니다. 먼저 CLI 상태를 확인합니다.

```bash
codex --version
codex login status
```

로그인 상태가 아니면 `codex login`을 실행합니다. 그다음 각각 별도 터미널에서 백엔드와 화면을 실행합니다.
CLI가 `PATH`에 없다면 백엔드 실행 전에 `CODEX_CLI_PATH`에 실행 파일의 절대 경로를 지정할 수 있습니다.

```bash
export CODEX_CLI_PATH=/absolute/path/to/codex
```

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

```bash
cd frontend
npm install
npm run dev
```

위 명령으로 백엔드는 `http://localhost:8001`에서, 화면은 `http://localhost:3000`에서 열립니다. API 문서는 `http://localhost:8001/docs`에서 확인할 수 있습니다. Codex CLI 실행 또는 로그인에 문제가 있으면 진단 화면은 볼 수 있지만 질문 답변 요청은 오류를 표시합니다.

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
| `POST /api/ask` | `{"scenario_id":"shared_gateway","question":"무엇부터 점검하나요?"}` | Codex CLI가 작성한 `answer`, 참조한 `finding_ids`·`fact_ids`, 미확인 사항 `limitations` |

`POST /api/diagnose`에는 `scenario_id`와 `data` 중 **하나만** 보냅니다. 직접 입력 형식의 합성 데이터 예시는 다음과 같습니다.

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

`assets.kind`는 `sensor`, `gateway`, `router`, `broker`, `server`, `database`, `sim`, `power` 중 하나이고, `status`는 `online`, `offline`, `unknown` 중 하나입니다. 필요하면 `data.sim_usage`에 `remaining_mb`, `average_daily_mb`, `source`를, `data.rain_evidence` 배열에 `sensor_id`, `nearby_rain_detected`, `local_rain_confirmed`, `source`를 추가할 수 있습니다. `POST /api/ask`는 샘플 시나리오 ID만 받으며 현장 상태를 새로 조회하지 않습니다. 답변에 포함된 사실·판단 ID는 현재 보고서의 ID와 대조합니다. LLM 설명은 원인 확정이나 자동 조치에 사용하지 않습니다.

## 샘플에서 확인할 판단

1. 마지막 측정값 `0`과 데이터 미수신을 구별합니다. 오래된 `0`은 현재값으로 간주하지 않습니다.
2. 여러 센서가 같은 경로에서 미수신이어도 공통 장비의 실제 고장 원인은 후보로 표시합니다.
3. 필리핀 샘플의 유심 잔량은 추정 위험이며 통신 차단을 입증하지 않습니다.
4. 인근 지역 강우만으로 현장 측정값 `0`을 고장으로 단정하지 않습니다. 현장 강우가 별도로 확인된 경우에만 막힘 등을 점검 후보로 제시합니다.

