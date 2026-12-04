# IoT Guardian API

센서 수신 현황과 장비 의존 관계를 분석하는 샘플 백엔드입니다. 화면은 **다섯 가지 샘플 시나리오**만 사용합니다. 직접 JSON 진단 API도 있지만 합성 테스트 데이터를 위한 로컬 입력입니다. 사내 API, PostgreSQL, MQTT, 통신사 API에는 연결하지 않습니다.

## 실행

Python 3.11 이상과 로그인된 Codex CLI가 필요합니다. macOS Apple Silicon에서 PyreWire 1.1.4 휠에 Wirelog 라이브러리가 포함됩니다. 백엔드 시작 전에 CLI 상태를 확인합니다.

```bash
codex --version
codex login status
```

로그인 상태가 아니면 `codex login`을 실행합니다. CLI가 `PATH`에 없다면 `CODEX_CLI_PATH`에 실행 파일의 절대 경로를 지정합니다.

```bash
export CODEX_CLI_PATH=/absolute/path/to/codex
```

```bash
cd backend
/opt/homebrew/bin/python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

`/opt/homebrew/bin/python3`이 없다면 설치된 Python 3.11 이상의 경로로 바꾸세요. API 문서는 `http://127.0.0.1:8001/docs`에서 볼 수 있습니다. 테스트는 `.venv/bin/python -m pytest -q`로 실행합니다.

## API

- `GET /api/health`: 실행 상태
- `GET /api/scenarios`: 샘플 시나리오 목록
- `POST /api/diagnose` with `{"scenario_id":"philippines_sim"}`: 샘플 분석
- `POST /api/diagnose` with `{"data":{...}}`: 합성 JSON 직접 입력 분석
- `POST /api/ask` with `{"scenario_id":"philippines_sim","question":"유심이 원인인가요?"}`: 샘플 보고서를 Codex CLI로 설명

`/api/ask`는 등록된 샘플 ID만 받습니다. 백엔드가 해당 샘플의 진단 보고서와 입력한 질문을 일회성·읽기 전용 Codex CLI 호출에 전달하고, 구조화된 JSON 답변을 받습니다. 답변의 `finding_ids`와 `fact_ids`는 현재 보고서의 ID와 대조합니다. CLI 실행·로그인·네트워크 또는 출력 검증에 실패하면 오류를 반환하며, 원시 CLI 로그와 로컬 경로는 응답에 넣지 않습니다. 진단 자체는 CLI 없이 실행됩니다.

**회사 데이터는 입력하지 마세요.** 샘플 보고서와 질문 문장은 CLI를 통해 모델 서비스로 전송될 수 있습니다. 질문에도 회사명, 실측값, 비공개 장비 식별자 등을 쓰지 마세요. 직접 JSON 진단 결과를 `/api/ask`에 전달하는 기능은 없습니다.

### 합성 직접 입력 예시

```json
{
  "data": {
    "site": "합성 필리핀 현장 1",
    "assets": [
      {"id": "rain-1", "label": "강우량계 1", "kind": "sensor", "depends_on": ["gateway-1"], "status": "unknown"},
      {"id": "gateway-1", "label": "게이트웨이 1", "kind": "gateway", "depends_on": ["router-1"], "status": "unknown"},
      {"id": "router-1", "label": "LTE 라우터 1", "kind": "router", "status": "unknown"}
    ],
    "readings": [
      {"sensor_id": "rain-1", "last_value": 0, "unit": "mm", "minutes_since_last_data": 65, "expected_interval_minutes": 10}
    ],
    "sim_usage": {"remaining_mb": 3, "average_daily_mb": 42, "source": "가상 통신사 포털"},
    "rain_evidence": [
      {"sensor_id": "rain-1", "nearby_rain_detected": true, "local_rain_confirmed": false, "source": "인근 관측소"}
    ]
  }
}
```

장비 `kind`는 `sensor`, `gateway`, `router`, `broker`, `server`, `database`, `sim`, `power` 중 하나입니다. `depends_on`은 데이터 수집 경로에서 해당 장비가 의존하는 상위 장비 ID 목록입니다. `status`는 `online`, `offline`, `unknown` 중 하나이며 `offline`은 실제로 관측한 미응답 상태일 때만 입력합니다. 장비 ID는 유일해야 하고 참조하는 장비가 모두 `assets`에 있어야 합니다. 위반 시 HTTP 422와 오류 설명을 반환합니다.

`minutes_since_last_data`가 기대 간격의 3배를 **초과**하면 미수신으로 분류합니다. `last_value`는 마지막으로 관측된 값이므로, 미수신 상태의 `0`은 현재 측정값 0으로 취급하지 않습니다. 수신 시각을 모르면 `minutes_since_last_data`를 `null`로 전달하고 미수신을 확정하지 않습니다. `average_daily_mb`가 0이면 잔여 일수는 계산하지 않습니다. 잔여 일수는 `remaining_mb / average_daily_mb` 추정값이며 사용량 조회 시각이 제공되지 않는다는 한계를 표시합니다.

## 판단 범위

PyreWire/Wirelog는 장비 간 직접·간접 의존성 영향과 같은 게이트웨이에 묶인 복수 센서의 미수신 패턴을 추론합니다. 수신 지연과 유심 잔량 계산은 Python에서 명시적으로 처리합니다. `findings[].status="confirmed"`는 **관측 패턴 확인**을 뜻할 수 있으며, 실제 장애 원인이 확인됐다는 뜻이 아닙니다. 원인은 `cause_candidates[]`에 후보로 표시하고 `evidence_ids`, `unknowns`, `checks`, `rule_ids`를 함께 반환합니다.

인근 지역의 비와 현장 측정값 0만으로 강우량계 장애를 판단하지 않습니다. 현장 강우가 별도로 확인되면 집수구 막힘 등을 점검 후보로 제안합니다. 장비 영향 목록인 `impacts` 역시 원인 확정과 구분합니다.
