# IoT 가디언 구조와 데이터 경계

## 목표와 현재 상태

센서 미수신이나 이상값이 생겼을 때 수신 이력, 장비 연결 관계, 통신 상태를 묶어 **확인된 사실 → 규칙 결과 → 원인 후보 → 점검 순서**를 보여준다. 화면은 다섯 가지 **샘플 시나리오**만 사용한다. `POST /api/diagnose`의 직접 JSON 입력은 합성 테스트용으로 남아 있다. 아래의 “에이전트”는 기능별 역할을 뜻하며, 독립적으로 움직이는 다중 에이전트 서버가 아니다. 진단은 하나의 FastAPI 프로세스에서 실행되고, 질문 답변은 그 프로세스가 일회성 Codex CLI 명령을 호출한다. 화면은 별도의 Next.js 개발 서버에서 동작한다.

```mermaid
flowchart LR
  A[샘플 시나리오] --> B[입력 검증·사실 정리]
  X[합성 JSON 직접 입력] --> B
  B --> C[수신 지연·유심·강우 조건 판단]
  C --> D[PyreWire 관계 추론]
  D --> E[진단 보고서·근거 ID]
  E --> G[Next.js 대시보드]
  A --> H[샘플 질문 API]
  H --> I[샘플 진단 보고서]
  I --> J[Codex CLI 설명]
  J --> G
```

## 역할별 입력·출력

| 역할 | 현재 구현 위치 | 입력 → 출력 | 현재 범위 |
| --- | --- | --- | --- |
| 데이터 수집·정규화 | `backend/app/models.py`, `scenarios.py`; `GET /api/scenarios`, `POST /api/diagnose` | 샘플 또는 합성 `DiagnosticInput` JSON → 센서·장비·강우·유심 사실 | 실시간 PostgreSQL/MQTT/SIM 수집기 없음. 화면은 샘플만 사용 |
| 이상 감지 | `backend/app/inference.py`의 Python 조건 | 마지막 수신 경과 시간, 기대 주기, 유심 잔량, 강우 증거 → 미수신 및 주의 조건 | 수신 간격 3배 초과를 미수신으로 분류. 측정값 `0`과 미수신을 구분. 임계값은 현재 고정 |
| Wirelog 추론 | `backend/app/inference.py`의 `WIRELOG_RULES`와 PyreWire `EasySession` | 장비 의존 관계·미응답·미수신 사실 → 공통 게이트웨이, 의존성 영향 범위 | 관계 추론만 담당. 영향 관계가 장애 원인 확정을 뜻하지 않음 |
| 근거 기반 설명 | `backend/app/codex_cli.py`; `POST /api/ask` | 샘플 시나리오 ID·질문·진단 보고서 → Codex CLI 답변, `finding_ids`, `fact_ids`, 한계 | CLI가 문장을 작성한다. 직접 입력 JSON의 진단 결과에 대한 질문은 받지 않음 |
| 대시보드 | `frontend/app/page.tsx` | 시나리오·진단·질문 API 응답 → 요약, 사실, 판단, 영향, 규칙, 답변 화면 | 샘플 시나리오 탐색용 UI. 실시간 모니터링 화면이나 알림 발송 기능 없음 |

`POST /api/diagnose`는 `{ "scenario_id": "shared_gateway" }` 또는 `{ "data": { ... } }` 중 하나만 받는다. `data`의 형식은 `backend/app/models.py`에 정의되어 있다. 결과의 `facts`는 입력 출처를, `findings`는 `evidence_ids`와 `rule_ids`를 가진다. `cause_candidates`는 원인 **후보**이고, `impacts`는 관측상 미응답 장비에 의존하는 대상이다. 자세한 실행법과 다섯 시나리오는 `README.md`를 참조한다.

## Codex CLI 설명 경로

1. `/api/ask`는 등록된 샘플 시나리오 ID만 허용하고, 백엔드가 해당 샘플을 다시 진단한다. 요청의 질문 문장과 그 진단 보고서가 CLI 프롬프트에 들어간다.
2. 백엔드는 Codex CLI를 일회성·읽기 전용 모드로 실행한다. 구조화된 JSON 출력 스키마로 `answer`, `finding_ids`, `fact_ids`, `limitations`를 받는다.
3. 반환된 사실·판단 ID는 진단 보고서의 ID와 대조한다. LLM 답변은 원인 후보의 상태나 규칙 결과를 수정하지 않는다.
4. CLI가 없거나 로그인·네트워크·출력 검증에 실패하면 답변 API가 오류를 반환한다. CLI 로그, 프롬프트, 로컬 경로는 화면에 노출하지 않는다.

## 샘플 데이터 경계

사내 센서 API, PostgreSQL, MQTT, 통신사 API는 연결하지 않는다. 직접 JSON 진단 API에는 합성 데이터만 넣는다. 직접 입력 결과를 `/api/ask`에 넘기는 경로는 없지만, **질문에 직접 쓴 내용**은 Codex CLI를 통해 모델 서비스에 전송될 수 있다. 질문에도 회사 데이터나 비공개 식별자를 넣지 않아야 한다.

CLI 설명은 근거를 읽기 쉽게 전달하기 위한 것이다. `0`과 미수신의 구별, 여러 센서의 공통 경로 추론, 유심 잔량 추정, 인근 강우와 현장 강우의 구별은 Python·PyreWire 규칙이 결정한다. CLI 답변이 실제 장애 원인을 확정하거나 자동 조치하지 않는다.

## 확인 기준

- 다섯 샘플 시나리오에서 진단의 사실 출처, 적용 규칙, 원인 후보와 미확인 사항이 API와 화면에서 일치한다.
- 질문 답변이 현재 샘플 보고서의 사실·판단 ID만 참조하고, CLI 실패 시 진단 화면은 계속 사용할 수 있다.
- 질문이나 직접 JSON 입력에 회사 데이터가 포함되지 않는다.

