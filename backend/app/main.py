from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .codex_cli import CodexCliError, answer_with_codex
from .inference import diagnose
from .models import (
    AskRequest,
    AskResponse,
    DiagnoseRequest,
    DiagnoseResponse,
    ScenariosResponse,
)
from .scenarios import SCENARIOS, scenario_summaries


app = FastAPI(
    title="IoT Guardian — Wirelog diagnostic API",
    version="0.1.0",
    description="Evidence-based IoT sensor diagnosis with explicit demo scenarios and raw input support.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/scenarios", response_model=ScenariosResponse)
def list_scenarios() -> ScenariosResponse:
    return ScenariosResponse(scenarios=scenario_summaries())


@app.post("/api/diagnose", response_model=DiagnoseResponse)
def diagnose_endpoint(request: DiagnoseRequest) -> DiagnoseResponse:
    if request.scenario_id is not None:
        selected = SCENARIOS.get(request.scenario_id)
        if selected is None:
            raise HTTPException(status_code=404, detail=f"unknown scenario_id: {request.scenario_id}")
        meta, data = selected
        return diagnose(data, meta.id, meta.title, demo=True)

    assert request.data is not None  # enforced by model validation
    return diagnose(request.data, "custom", f"{request.data.site} 직접 입력", demo=False)


@app.post("/api/ask", response_model=AskResponse)
def ask_endpoint(request: AskRequest) -> AskResponse:
    selected = SCENARIOS.get(request.scenario_id)
    if selected is None:
        raise HTTPException(status_code=404, detail=f"unknown scenario_id: {request.scenario_id}")
    meta, data = selected
    report = diagnose(data, meta.id, meta.title, demo=True)
    try:
        return answer_with_codex(report, request.question)
    except CodexCliError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
