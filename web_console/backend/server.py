#!/usr/bin/env python3
"""
GUIDE Advisory Dispatch Console — FastAPI Backend
=================================================
Serves the 5-view GUIDE Vue 3 web console wired directly to the real Python
deterministic safety engines (`frozen vNext` and `R26 v2`), the standard-cited
knowledge base (50 occupations, 44 rules, 76 counterexamples, 4 crews, 20
experience cases, equipment taxonomy), and all 60 stratified PHMSA RQ1 incidents.

Run from repository root:
    python3 web_console/backend/server.py
"""
from __future__ import annotations

import importlib.util
import json
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
RQ1_DIR = REPO_ROOT / "data" / "evaluation" / "RQ1_60cases"
KB_DIR = REPO_ROOT / "kb"
PHMSA_STATS_PATH = REPO_ROOT / "data" / "phmsa_corpus" / "phmsa_statistics.json"
FRONTEND_DIST = REPO_ROOT / "web_console" / "frontend" / "dist"

# Load the portable in-memory bootstrapper from scripts/a2_bootstrap.py
_boot_path = REPO_ROOT / "scripts" / "a2_bootstrap.py"
_spec = importlib.util.spec_from_file_location("a2_local_bootstrap", _boot_path)
if _spec is None or _spec.loader is None:
    raise RuntimeError(f"Unable to load bootstrapper at {_boot_path}")
_boot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_boot)

_engine_lock = threading.Lock()
_active_engine_name = ""
_active_engine: dict[str, Any] = {}


def _get_engine(engine: str = "frozen") -> tuple[str, dict[str, Any]]:
    """Load `frozen` (frozen vNext) or `r26_v2` (R26 v2 release) via a2_bootstrap."""
    global _active_engine_name, _active_engine
    normalized = "r26_v2" if engine in ("r26", "r26_v2", "release") else "frozen"
    if _active_engine_name == normalized and _active_engine:
        return normalized, _active_engine
    root = _boot.RELEASE if normalized == "r26_v2" else _boot.FROZEN
    _active_engine = _boot.load(root=root, kb_dir=KB_DIR)
    _active_engine_name = normalized
    return normalized, _active_engine


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


# Preload audited KB assets once at startup (read-only)
_OCC_KB = _load_json(KB_DIR / "occupations_kb.json")
_FAULT_KB = _load_json(KB_DIR / "fault_mapping.json")
_CE_KB = _load_json(KB_DIR / "counterexamples.json")
_CREW_KB = _load_json(KB_DIR / "crew_registry.json")
_CASE_LIB_KB = _load_json(KB_DIR / "case_library.json")
_EQUIP_KB = _load_json(KB_DIR / "equipment_kb.json")
_PHMSA_STATS = _load_json(PHMSA_STATS_PATH)

OCC_MAP: dict[str, dict[str, Any]] = {
    o["id"]: {
        "id": o["id"],
        "title_en": o.get("title_en", o["id"]),
        "title_cn": o.get("title_cn", ""),
        "domain": o.get("domain", ""),
        "in_crew": o.get("in_crew", ""),
        "fault_coverage": o.get("fault_coverage", []),
        "certifications": o.get("certifications", []),
        "skill_matrix": o.get("skill_matrix", {}),
        "typical_response_time_minutes": o.get("typical_response_time_minutes"),
    }
    for o in _OCC_KB.get("occupations", [])
}

# Verified standard citations strictly matching audited KB & manuscript Section III
RULE_CITATIONS: dict[str, str] = {
    "P2.severity5.occupation": "GB 32167-2015 · Sev-5 Policy",
    "P2.escalation": "GB 32167-2015 · Escalation Policy",
    "HSO.override.static": "HSO Policy · GB 32167-2015",
    "final.primary_not_in_support": "Structural Disjointness Invariant",
    "P1.pressure_ratio": "GB 50251-2015 · API 579-1",
    "P1.ffs_trigger": "API 579-1 · GB/T 19624-2019",
    "high_confidence_mapping": "KB Fault Mapping (conf >= 0.85)",
}

CORE_POLICIES: list[dict[str, str]] = [
    {
        "id": "P1",
        "name": "Process-Safety Staffing",
        "semantics": "pressure_ratio >= 0.85 => OCC_001; FFS trigger => OCC_014; welding (OCC_008/009) => OCC_037",
        "repair": "Conditional (welding via static HSO; pressure/FFS when observed)",
        "baseline": "Missing pressure/FFS -> NOT_EVALUABLE",
        "r26_v2": "Preserved",
        "standard_basis": "GB 50251-2015 · API 579-1 · GB/T 19624-2019",
    },
    {
        "id": "P2",
        "name": "Emergency Escalation",
        "semantics": "severity >= 4 => REQUIRED/CRITICAL; severity = 5 => mandatory OCC_029 & OCC_030",
        "repair": "Full deterministic repair (P2_guard + HSO)",
        "baseline": "100% detected & repaired (7/7 baseline; 25/25 unified)",
        "r26_v2": "Preserved",
        "standard_basis": "GB 32167-2015 (§§6–9)",
    },
    {
        "id": "P3",
        "name": "Non-Empty Primary Lead",
        "semantics": "Dispatch plan must assign a non-empty certified primary lead occupation",
        "repair": "Detection & routing (never fabricates unverified lead)",
        "baseline": "Checked joint primary+support emptiness",
        "r26_v2": "F1: empty primary -> FAIL (PRIMARY_REQUIRED)",
        "standard_basis": "Core Dispatch Invariant",
    },
    {
        "id": "P4",
        "name": "Fault-Capability Match",
        "semantics": "Primary occupation's fault_coverage must include incident fault_type",
        "repair": "Exhaustive detection; conditional heuristic (conf >= 0.85) only",
        "baseline": "Repair-boundary contrast rule",
        "r26_v2": "Empty primary -> NOT_EVALUABLE",
        "standard_basis": "OCC Taxonomy · 44 Mapping Rules",
    },
    {
        "id": "P5",
        "name": "Emergency Crew Priority",
        "semantics": "severity >= 4 => canonical CREW_EMERGENCY dispatch crew",
        "repair": "Full deterministic override (HSO)",
        "baseline": "Prefix matching on crew string",
        "r26_v2": "F3: exact 4-crew canonical registry membership",
        "standard_basis": "Crew Registry · GB 32167-2015",
    },
    {
        "id": "P6",
        "name": "Novel-Case Confidence",
        "semantics": "Unseen incident pattern with reported confidence > 0.90 triggers review",
        "repair": "Epistemic review flag (WARN)",
        "baseline": "WARN -> review_flags -> REVIEW",
        "r26_v2": "Preserved",
        "standard_basis": "Uncertainty Calibration Policy",
    },
    {
        "id": "P7",
        "name": "76-Rule Counterexamples",
        "semantics": "76 engineering counterexample constraints (primary hit -> FAIL; support -> WARN)",
        "repair": "Detection & conservative routing",
        "baseline": "Whole-rule abstention on missing pressure",
        "r26_v2": "F4/F5: per-rule 3-state check; primary FAIL -> hard_violations",
        "standard_basis": "76 Audited Engineering Counterexamples",
    },
]

DEFAULT_CASE_DIR = "PHMSA_gas_transmission_20220127"

app = FastAPI(
    title="GUIDE Advisory Dispatch Console API",
    version="1.0.0",
    description="Live deterministic safety engine and KB explorer for GUIDE (frozen vNext & R26 v2).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rewrite_guide_api_prefix(request, call_next):
    """Allow the compiled Vue SPA (`/guide-api/...`) to talk directly to port 8765."""
    path = request.scope.get("path", "")
    if path.startswith("/guide-api/"):
        request.scope["path"] = "/api/" + path[len("/guide-api/"):]
    return await call_next(request)


def _build_provenance_rows(src: dict[str, Any], inject_telemetry: bool = False) -> list[dict[str, str]]:
    orig = src.get("phmsa_original", {})
    return [
        {"field": "narrative", "value": "PHMSA report text", "state": "SOURCE_OBSERVED"},
        {"field": "commodity", "value": str(src.get("commodity", "N/A")), "state": "SOURCE_OBSERVED"},
        {"field": "pipeline_family", "value": str(orig.get("dataset", "N/A")), "state": "SOURCE_OBSERVED"},
        {"field": "fault_type", "value": str(src.get("type", "N/A")), "state": "PROJECT_DERIVED"},
        {"field": "severity_tier", "value": f"{src.get('severity', '?')} / 5", "state": "PROJECT_DERIVED"},
        {
            "field": "pressure_ratio",
            "value": "0.90 (synthetic test)" if inject_telemetry else "not provided",
            "state": "SYNTHETIC_PROBE" if inject_telemetry else "MISSING_UNKNOWN",
        },
        {
            "field": "has_ffs_trigger",
            "value": "true (synthetic test)" if inject_telemetry else "not provided",
            "state": "SYNTHETIC_PROBE" if inject_telemetry else "MISSING_UNKNOWN",
        },
        {"field": "pipe_age / cp_status", "value": "not provided", "state": "MISSING_UNKNOWN"},
    ]


def _format_rule_verdicts(
    pre_v: dict[str, Any],
    post_v: dict[str, Any],
    guarded: dict[str, Any],
    src: dict[str, Any],
    inject_telemetry: bool,
) -> list[dict[str, Any]]:
    pre_hard = pre_v.get("hard_violations", []) or []
    post_hard = post_v.get("hard_violations", []) or []
    post_flags = post_v.get("review_flags", []) or []
    sev = src.get("severity", 0)
    ftype = src.get("type", "FAULT_LEAK")

    def _status_for(rule_id: str) -> tuple[str, str, str]:
        pre_fail = any(str(h).startswith(rule_id) for h in pre_hard)
        post_fail = any(str(h).startswith(rule_id) for h in post_hard)
        not_eval = any(str(f).startswith(f"{rule_id}:NOT_EVALUABLE") for f in post_flags)
        warn = any(str(f) == rule_id or str(f).startswith(f"{rule_id}:WARN") for f in post_flags)
        pre_s = "FAIL" if pre_fail else ("NOT_EVALUABLE" if not_eval else "PASS")
        post_s = "FAIL" if post_fail else ("NOT_EVALUABLE" if not_eval else ("WARN" if warn else "PASS"))
        if pre_fail and post_s == "PASS":
            return pre_s, post_s, "REPAIRED"
        return pre_s, post_s, post_s

    rule_meta = [
        (
            "P1",
            "Process-Safety Staffing",
            "pressure_ratio / FFS missing" if not inject_telemetry else "PR=0.90 -> OCC_001, FFS -> OCC_014",
        ),
        ("P2", "Emergency Escalation", f"Sev-{sev} escalation ({guarded.get('escalation', 'NORMAL')})"),
        ("P3", "Non-Empty Primary Lead", f"Lead assigned ({guarded.get('primary', 'N/A')})"),
        ("P4", "Fault-Capability Match", f"Primary covers {ftype}"),
        ("P5", "Emergency Crew Priority", f"{guarded.get('crew', 'N/A')} verified"),
        ("P6", "Novel-Case Confidence", f"conf = {float(guarded.get('confidence', 0)):.2f} (threshold 0.90)"),
        (
            "P7",
            "76-Rule Counterexamples",
            "Pressure-gated rules held" if not inject_telemetry else "All 76 rules evaluated",
        ),
    ]
    out = []
    for rid, name, note in rule_meta:
        pre_s, post_s, badge = _status_for(rid)
        if pre_s == "FAIL" and post_s == "PASS":
            note = f"Pre-guard {rid} violation -> Repaired deterministically"
        elif post_s == "FAIL":
            matching = [str(h) for h in post_hard if str(h).startswith(rid)]
            if matching:
                note = matching[0]
        out.append({
            "id": rid,
            "name": name,
            "pre": pre_s,
            "post": post_s,
            "badge": badge,
            "note": note,
        })
    return out


def _run_case(case_dir_name: str, inject_telemetry: bool = False, engine: str = "frozen") -> dict[str, Any]:
    cdir = RQ1_DIR / case_dir_name
    if not cdir.is_dir():
        raise HTTPException(status_code=404, detail=f"Case not found: {case_dir_name}")

    src = _load_json(cdir / "source_input.json")
    raw = _load_json(cdir / "raw_candidate.json")
    prov_meta = _load_json(cdir / "provenance.json")

    with _engine_lock:
        eng_name, eng = _get_engine(engine)
        CandidateDispatch = eng["CandidateDispatch"]
        ExecutionStatus = eng["ExecutionStatus"]
        GuardPipeline = eng["GuardPipeline"]
        verify_deterministic = eng["verify_deterministic"]
        route_from_guarded = eng["route_from_guarded"]

        fault = dict(src)
        prov_sidecar: dict[str, str] | None = None
        if inject_telemetry:
            fault["pressure_ratio"] = 0.90
            fault["has_ffs_trigger"] = True
            prov_sidecar = {
                "pressure_ratio": "SOURCE_OBSERVED",
                "has_ffs_trigger": "SOURCE_OBSERVED",
            }
        elif prov_meta:
            prov_sidecar = prov_meta

        cand = CandidateDispatch(
            primary=raw.get("primary", "") or "",
            support=tuple(raw.get("support") or ()),
            crew=raw.get("crew", "") or "",
            engineer=raw.get("engineer", "") or "",
            escalation=raw.get("escalation", "") or "",
            actions=tuple(raw.get("actions") or ()),
            confidence=float(raw.get("confidence", 0.0) or 0.0),
        )

        t0 = time.perf_counter()
        pre_obj = verify_deterministic(cand, fault, None, prov_sidecar)
        gp = GuardPipeline()
        g_live = gp.apply(cand, fault)
        post_obj = verify_deterministic(g_live.candidate, fault, None, prov_sidecar)
        r_obj = route_from_guarded(
            g_live,
            ExecutionStatus(
                converged=True,
                stop_reason="FINAL",
                fallback_reason="",
                iteration_count=1,
                latency_ms=0.0,
            ),
            post_obj,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    pre_v = {
        "overall": getattr(pre_obj, "overall", "PASS"),
        "hard_violations": list(getattr(pre_obj, "hard_violations", ()) or ()),
        "review_flags": list(getattr(pre_obj, "review_flags", ()) or ()),
    }
    post_v = {
        "overall": getattr(post_obj, "overall", "PASS"),
        "hard_violations": list(getattr(post_obj, "hard_violations", ()) or ()),
        "review_flags": list(getattr(post_obj, "review_flags", ()) or ()),
    }
    route_res = {
        "route": getattr(r_obj, "route", "REVIEW"),
        "reason": getattr(r_obj, "reason", "Verified"),
    }
    guarded_out = {
        "primary": g_live.candidate.primary,
        "support": list(g_live.candidate.support),
        "crew": g_live.candidate.crew,
        "engineer": g_live.candidate.engineer,
        "escalation": g_live.candidate.escalation,
        "actions": list(getattr(g_live.candidate, "actions", ()) or ()),
        "confidence": g_live.candidate.confidence,
    }
    patches = []
    for idx, p in enumerate(getattr(g_live, "patches", ()) or (), start=1):
        rid = getattr(p, "rule_id", "")
        patches.append({
            "index": idx,
            "source": getattr(p, "source", ""),
            "rule_id": rid,
            "field": getattr(p, "field", ""),
            "old_value": getattr(p, "old_value", None),
            "new_value": getattr(p, "new_value", None),
            "reason": getattr(p, "reason", ""),
            "citation": RULE_CITATIONS.get(rid, "GB 32167-2015 · KB Safety Rule"),
        })

    orig = src.get("phmsa_original", {})
    case_uid = prov_meta.get("uid") or f"PHMSA::{orig.get('dataset', 'unknown')}::{orig.get('report_number', case_dir_name)}"

    return {
        "case_dir": case_dir_name,
        "case_uid": case_uid,
        "engine": eng_name,
        "inject_telemetry": inject_telemetry,
        "telemetry_mode": "synthetic_counterfactual" if inject_telemetry else "recorded_incident",
        "telemetry_is_synthetic": bool(inject_telemetry),
        "provenance_audit_note": (
            "Counterfactual simulation only: pressure_ratio=0.90 and has_ffs_trigger=True are synthetic test probes, not live field SCADA observations."
            if inject_telemetry
            else "Original PHMSA incident provenance preserved; missing telemetry remains MISSING_UNKNOWN."
        ),
        "latency_ms": latency_ms,
        "source_input": src,
        "provenance_rows": _build_provenance_rows(src, inject_telemetry=inject_telemetry),
        "raw_candidate": raw,
        "guarded_candidate": guarded_out,
        "patches": patches,
        "pre_verification": pre_v,
        "post_verification": post_v,
        "rule_verdicts": _format_rule_verdicts(pre_v, post_v, guarded_out, src, inject_telemetry),
        "route_result": route_res,
        "occupations": OCC_MAP,
    }


@app.get("/api/health")
def health():
    case_count = sum(1 for p in RQ1_DIR.iterdir() if p.is_dir() and p.name.startswith("PHMSA_"))
    return JSONResponse({
        "status": "ok",
        "engines": ["frozen", "r26_v2"],
        "counts": {
            "phmsa_benchmark_cases": case_count,
            "phmsa_corpus_records": _PHMSA_STATS.get("total_incidents", 9616),
            "occupations": len(_OCC_KB.get("occupations", [])),
            "mapping_rules": len(_FAULT_KB.get("mapping_rules", [])),
            "counterexamples": len(_CE_KB.get("counterexamples", [])),
            "crews": len(_CREW_KB.get("crew_types", [])),
            "experience_cases": len(_CASE_LIB_KB.get("cases", [])),
        },
    })


@app.get("/api/cases")
def list_cases():
    dirs = sorted([p.name for p in RQ1_DIR.iterdir() if p.is_dir() and p.name.startswith("PHMSA_")])
    items = []
    for name in dirs:
        src = _load_json(RQ1_DIR / name / "source_input.json")
        gr = _load_json(RQ1_DIR / name / "guard_result.json")
        pre = _load_json(RQ1_DIR / name / "pre_guard_verification.json")
        post = _load_json(RQ1_DIR / name / "post_guard_verification.json")
        rr = _load_json(RQ1_DIR / name / "route_result.json")
        orig = src.get("phmsa_original", {})
        desc = str(src.get("description", "") or "")
        items.append({
            "case_dir": name,
            "case_uid": f"PHMSA::{orig.get('dataset', '')}::{orig.get('report_number', '')}",
            "report_number": str(orig.get("report_number", "")),
            "dataset": str(orig.get("dataset", "")),
            "commodity": str(src.get("commodity", "")),
            "severity": int(src.get("severity", 0) or 0),
            "fault_type": str(src.get("type", "")),
            "mechanism": str(src.get("mechanism", "")),
            "patch_count": len(gr.get("patches", [])),
            "pre_hard_count": len(pre.get("hard_violations", []) or []),
            "post_hard_count": len(post.get("hard_violations", []) or []),
            "route": str(rr.get("route", "REVIEW")),
            "narrative_preview": desc[:180] + ("..." if len(desc) > 180 else ""),
        })
    return JSONResponse({"default_case": DEFAULT_CASE_DIR, "total": len(items), "cases": items})


@app.get("/api/case/{case_dir}")
def get_case(
    case_dir: str,
    inject_telemetry: bool = Query(default=False),
    engine: str = Query(default="frozen"),
):
    return JSONResponse(_run_case(case_dir, inject_telemetry=inject_telemetry, engine=engine))


class CaseQuery(BaseModel):
    case_dir: str = DEFAULT_CASE_DIR
    inject_telemetry: bool = False
    engine: str = "frozen"


@app.post("/api/evaluate")
def evaluate_case(req: CaseQuery):
    return JSONResponse(_run_case(req.case_dir, inject_telemetry=req.inject_telemetry, engine=req.engine))


@app.get("/api/kb/rules")
def get_kb_rules():
    return JSONResponse({
        "policies": CORE_POLICIES,
        "mapping_rules": _FAULT_KB.get("mapping_rules", []),
        "counterexamples": _CE_KB.get("counterexamples", []),
        "counts": {
            "policies": len(CORE_POLICIES),
            "mapping_rules": len(_FAULT_KB.get("mapping_rules", [])),
            "counterexamples": len(_CE_KB.get("counterexamples", [])),
        },
    })


@app.get("/api/kb/roles")
def get_kb_roles():
    return JSONResponse({
        "domains": _OCC_KB.get("domains", {}),
        "occupations": _OCC_KB.get("occupations", []),
        "crews": _CREW_KB.get("crew_types", []),
        "equipment_categories": _EQUIP_KB.get("equipment_categories", []),
        "counts": {
            "domains": len(_OCC_KB.get("domains", {})),
            "occupations": len(_OCC_KB.get("occupations", [])),
            "crews": len(_CREW_KB.get("crew_types", [])),
            "equipment_categories": len(_EQUIP_KB.get("equipment_categories", [])),
        },
    })


@app.get("/api/kb/cases")
def get_kb_cases():
    return JSONResponse({
        "experience_cases": _CASE_LIB_KB.get("cases", []),
        "phmsa_statistics": _PHMSA_STATS,
        "counts": {
            "experience_cases": len(_CASE_LIB_KB.get("cases", [])),
            "phmsa_corpus_records": _PHMSA_STATS.get("total_incidents", 9616),
        },
    })


@app.get("/api/audit/{case_dir}")
def get_case_audit(
    case_dir: str,
    inject_telemetry: bool = Query(default=False),
    engine: str = Query(default="frozen"),
):
    payload = _run_case(case_dir, inject_telemetry=inject_telemetry, engine=engine)
    return JSONResponse({
        "schema": "GUIDE-AUDIT-TRACE-1",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "case_uid": payload["case_uid"],
        "engine": payload["engine"],
        "inject_telemetry": payload["inject_telemetry"],
        "telemetry_mode": payload["telemetry_mode"],
        "telemetry_is_synthetic": payload["telemetry_is_synthetic"],
        "provenance_audit_note": payload["provenance_audit_note"],
        "latency_ms": payload["latency_ms"],
        "provenance": payload["provenance_rows"],
        "raw_candidate": payload["raw_candidate"],
        "guarded_candidate": payload["guarded_candidate"],
        "guard_patches": payload["patches"],
        "pre_verification": payload["pre_verification"],
        "post_verification": payload["post_verification"],
        "route_result": payload["route_result"],
    })


# Optional production static serving if frontend is built (`npm run build`)
if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    def serve_spa_root():
        return FileResponse(str(FRONTEND_DIST / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)
