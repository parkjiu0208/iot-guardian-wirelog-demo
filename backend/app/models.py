from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


AssetKind = Literal["sensor", "gateway", "router", "broker", "server", "database", "sim", "power"]
AssetStatus = Literal["online", "offline", "unknown"]


class Asset(BaseModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    kind: AssetKind
    depends_on: list[str] = Field(default_factory=list)
    status: AssetStatus = "unknown"


class SensorReading(BaseModel):
    sensor_id: str = Field(min_length=1)
    last_value: float | None = None
    unit: str = ""
    minutes_since_last_data: float | None = Field(default=None, ge=0)
    expected_interval_minutes: float = Field(default=10, gt=0)


class SimUsage(BaseModel):
    remaining_mb: float = Field(ge=0)
    average_daily_mb: float = Field(ge=0)
    source: str = Field(default="통신사 사용량 조회", min_length=1)


class RainEvidence(BaseModel):
    sensor_id: str = Field(min_length=1)
    nearby_rain_detected: bool | None = None
    local_rain_confirmed: bool | None = None
    source: str = Field(default="현장 관측", min_length=1)


class DiagnosticInput(BaseModel):
    site: str = Field(min_length=1)
    assets: list[Asset] = Field(min_length=1)
    readings: list[SensorReading] = Field(default_factory=list)
    sim_usage: SimUsage | None = None
    rain_evidence: list[RainEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_references(self) -> "DiagnosticInput":
        asset_by_id = {asset.id: asset for asset in self.assets}
        if len(asset_by_id) != len(self.assets):
            raise ValueError("asset id must be unique")
        for asset in self.assets:
            for parent in asset.depends_on:
                if parent not in asset_by_id:
                    raise ValueError(f"asset '{asset.id}' depends on unknown asset '{parent}'")
                if parent == asset.id:
                    raise ValueError(f"asset '{asset.id}' cannot depend on itself")
        reading_ids = [reading.sensor_id for reading in self.readings]
        if len(reading_ids) != len(set(reading_ids)):
            raise ValueError("reading sensor_id must be unique")
        for sensor_id in reading_ids:
            if sensor_id not in asset_by_id or asset_by_id[sensor_id].kind != "sensor":
                raise ValueError(f"reading references unknown sensor '{sensor_id}'")
        rain_ids = [evidence.sensor_id for evidence in self.rain_evidence]
        if len(rain_ids) != len(set(rain_ids)):
            raise ValueError("rain_evidence sensor_id must be unique")
        for sensor_id in rain_ids:
            if sensor_id not in asset_by_id or asset_by_id[sensor_id].kind != "sensor":
                raise ValueError(f"rain_evidence references unknown sensor '{sensor_id}'")
        return self


class DiagnoseRequest(BaseModel):
    scenario_id: str | None = None
    data: DiagnosticInput | None = None

    @model_validator(mode="after")
    def exactly_one_source(self) -> "DiagnoseRequest":
        if (self.scenario_id is None) == (self.data is None):
            raise ValueError("provide exactly one of scenario_id or data")
        return self


class AskRequest(BaseModel):
    scenario_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=1000)


class ScenarioSummary(BaseModel):
    id: str
    title: str
    description: str


class ScenariosResponse(BaseModel):
    scenarios: list[ScenarioSummary]


class Summary(BaseModel):
    headline: str
    detail: str
    severity: Literal["info", "warning", "critical"]


class Fact(BaseModel):
    id: str
    label: str
    value: str
    source: str


class CauseCandidate(BaseModel):
    label: str
    status: Literal["candidate", "confirmed"]


class Finding(BaseModel):
    id: str
    title: str
    status: Literal["candidate", "confirmed", "informational"]
    severity: Literal["info", "warning", "critical"]
    cause_candidates: list[CauseCandidate]
    evidence_ids: list[str]
    unknowns: list[str]
    checks: list[str]
    rule_ids: list[str]


class Impact(BaseModel):
    asset_id: str
    asset_label: str
    cause_asset_id: str
    cause_asset_label: str
    relationship: Literal["dependency_impact"] = "dependency_impact"


class RuleDescription(BaseModel):
    id: str
    description: str


class DiagnoseResponse(BaseModel):
    scenario_id: str
    scenario_title: str
    summary: Summary
    facts: list[Fact]
    findings: list[Finding]
    impacts: list[Impact]
    rules: list[RuleDescription]


class AskResponse(BaseModel):
    scenario_id: str
    question: str
    answer: str
    finding_ids: list[str]
    fact_ids: list[str]
    limitations: list[str]
