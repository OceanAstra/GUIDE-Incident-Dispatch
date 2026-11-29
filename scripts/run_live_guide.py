#!/usr/bin/env python3
"""
run_live_guide.py — Standalone Configurable Live LLM Runner for GUIDE
=====================================================================
Runs the complete GUIDE advisory dispatch pipeline on ANY new pipeline incident:
  Input -> 3-State Field Provenance -> Standard-Cited KB Grounding ->
  Single-Shot LLM Generation (OpenAI- or Anthropic-compatible API) ->
  Strict Schema Gate (reusing vnext_source.contracts.SCHEMA_VALIDATION_RULES) ->
  7-Stage GuardPipeline -> 3-Valued Verifier (P1-P7) ->
  5-Branch Conservative Router -> Auditable JSON Dispatch Proposal.

Design guarantees:
- Zero external Python dependencies (uses Python stdlib `urllib.request`).
- Does NOT modify any file in `src/frozen_for_reported_RQs/` or `src/R26_v2_release/`.
- Enforces strict schema validation (no unknown keys, no aliases, no silent type coercion).
- Any API error, malformed JSON, or schema violation returns a structured JSON payload
  routed conservatively to `ESCALATE` (never uncaught traceback, never `ACCEPT`).
- Supports `--engine r26_v2` (recommended default for live use) or `--engine frozen`.
- Supports `--dry-run` for offline end-to-end testing without an API key.

Examples:
  # Offline dry-run smoke test (no API key required)
  python3 scripts/run_live_guide.py --dry-run

  # Live run with DeepSeek / Qwen / OpenAI-compatible API
  export GUIDE_API_KEY="your-api-key"
  python3 scripts/run_live_guide.py \
      --provider openai \
      --base-url https://api.deepseek.com/v1 \
      --model deepseek-chat \
      --fault-type FAULT_LEAK --severity 5 --commodity "NATURAL GAS" \
      --narrative "High-pressure transmission line corrosion leak near valve station."

  # Live run with Anthropic-compatible API
  export ANTHROPIC_API_KEY="your-api-key"
  python3 scripts/run_live_guide.py \
      --provider anthropic \
      --model claude-3-5-haiku-latest \
      --fault-type FAULT_RUPTURE --severity 5 \
      --narrative "Excavation strike caused pipeline rupture and gas plume."
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
KB_DIR = REPO_ROOT / "kb"

# Load the portable in-memory bootstrapper without touching frozen source bytes
_boot_spec = importlib.util.spec_from_file_location("a2_local_bootstrap", REPO_ROOT / "scripts" / "a2_bootstrap.py")
if _boot_spec is None or _boot_spec.loader is None:
    raise RuntimeError("Unable to load scripts/a2_bootstrap.py")
_boot = importlib.util.module_from_spec(_boot_spec)
_boot_spec.loader.exec_module(_boot)

CANONICAL_ESCALATIONS = frozenset({"NORMAL", "REQUIRED", "CRITICAL"})


def _load_kb_context(fault_type: str, severity: int) -> dict[str, Any]:
    occ_kb = json.loads((KB_DIR / "occupations_kb.json").read_text(encoding="utf-8"))
    rules_kb = json.loads((KB_DIR / "fault_mapping.json").read_text(encoding="utf-8"))
    ce_kb = json.loads((KB_DIR / "counterexamples.json").read_text(encoding="utf-8"))
    crew_kb = json.loads((KB_DIR / "crew_registry.json").read_text(encoding="utf-8"))

    matched_occs = [
        {
            "id": o["id"],
            "title_en": o.get("title_en", ""),
            "domain": o.get("domain", ""),
            "in_crew": o.get("in_crew", ""),
        }
        for o in occ_kb.get("occupations", [])
        if fault_type in (o.get("fault_coverage") or [])
    ][:12]

    matched_rules = [
        {
            "rule_id": r["rule_id"],
            "primary": r["primary_occupation"],
            "support": r.get("support_occupations", []),
            "crew": r["crew"],
            "citation": r.get("authoritative_source", ""),
            "confidence_base": r.get("confidence_base", 0.8),
        }
        for r in rules_kb.get("mapping_rules", [])
        if (r.get("conditions") or {}).get("fault_type") == fault_type
    ][:6]

    matched_ces = [
        {
            "blocked_occ": c["occ_id"],
            "reason": c.get("rejection_reason", ""),
            "alternative": c.get("suggested_alternative", ""),
        }
        for c in ce_kb.get("counterexamples", [])
        if c.get("fault_type") == fault_type
    ][:8]

    crews = [c["id"] for c in crew_kb.get("crew_types", [])]
    return {
        "candidate_occupations": matched_occs,
        "matched_rules": matched_rules,
        "counterexamples": matched_ces,
        "canonical_crews": crews,
        "severity": severity,
    }


def _build_prompts(fault: dict[str, Any], provenance: dict[str, str], kb_ctx: dict[str, Any]) -> tuple[str, str]:
    system_prompt = (
        "You are GUIDE, a pipeline emergency incident dispatch advisor. "
        "Return ONLY a single valid JSON object with EXACTLY these 7 keys: "
        "primary (non-empty str OCC_XXX), support (list[str] of OCC_XXX), crew (one of CREW_EMERGENCY, "
        "CREW_INSPECTION, CREW_CONSTRUCTION, CREW_NDT), engineer (str OCC_XXX or empty string \"\"), "
        "escalation (one of NORMAL, REQUIRED, CRITICAL), actions (list[str]), confidence (float in [0.0, 1.0]). "
        "Do not include extra keys and do not invent telemetry marked MISSING_UNKNOWN."
    )
    user_prompt = json.dumps(
        {
            "incident": fault,
            "field_provenance": provenance,
            "grounded_kb_context": kb_ctx,
        },
        ensure_ascii=False,
        indent=2,
    )
    return system_prompt, user_prompt


def _extract_json_object(text: str) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty LLM response text")
    cleaned = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.S)
    if m:
        cleaned = m.group(1)
    else:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    obj = json.loads(cleaned)
    if not isinstance(obj, dict):
        raise ValueError("LLM response did not decode to a JSON object")
    return obj


def _call_openai_compatible(base_url: str, api_key: str, model: str, system_prompt: str, user_prompt: str, timeout: int) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.0,
            "max_tokens": 1024,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload["choices"][0]["message"]["content"]


def _call_anthropic_compatible(base_url: str, api_key: str, model: str, system_prompt: str, user_prompt: str, timeout: int) -> str:
    url = base_url.rstrip("/") + "/v1/messages"
    body = json.dumps(
        {
            "model": model,
            "temperature": 0.0,
            "max_tokens": 1024,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    blocks = payload.get("content", [])
    return "".join(b.get("text", "") for b in blocks if isinstance(b, dict))


def _validate_schema(raw: Any, schema_rules: dict[str, Any] | None = None) -> tuple[bool, list[dict[str, Any]]]:
    """Strict SINGLE_RAW schema validation aligned with vnext_source.contracts.SCHEMA_VALIDATION_RULES.

    Zero silent coercion: rejects unknown fields, aliases, missing canonical keys,
    wrong field types, boolean confidence, and out-of-range/non-finite confidence.
    """
    errors: list[dict[str, Any]] = []
    if not isinstance(raw, dict):
        return False, [{"code": "TYPE_MISMATCH", "field": "$root", "message": "Candidate payload must be a JSON object"}]

    canonical = (schema_rules or {}).get(
        "canonical_fields",
        frozenset({"primary", "support", "crew", "engineer", "escalation", "actions", "confidence"}),
    )
    known_aliases = (schema_rules or {}).get("known_aliases", frozenset())

    # 1. Reject unknown keys & known aliases
    for k in sorted(set(raw.keys()) - set(canonical)):
        code = "ALIAS_REJECTED" if k in known_aliases else "UNKNOWN_FIELD"
        errors.append({
            "code": code,
            "field": str(k),
            "message": f"Unexpected key `{k}` not in canonical schema {sorted(canonical)}",
        })

    # 2. Require all 7 canonical fields
    for k in sorted(canonical):
        if k not in raw:
            errors.append({
                "code": "MISSING_FIELD",
                "field": k,
                "message": f"Missing required canonical key `{k}`",
            })

    # 3. Strict per-field type & domain checks (no coercion)
    if "primary" in raw:
        v = raw["primary"]
        if not isinstance(v, str) or not v.strip():
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "primary",
                "message": "`primary` must be a non-empty string occupation ID",
            })

    if "support" in raw:
        v = raw["support"]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "support",
                "message": "`support` must be a list of strings (list[str])",
            })

    if "crew" in raw:
        v = raw["crew"]
        if not isinstance(v, str) or not v.strip():
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "crew",
                "message": "`crew` must be a non-empty string crew ID",
            })

    if "engineer" in raw:
        v = raw["engineer"]
        if not isinstance(v, str):
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "engineer",
                "message": "`engineer` must be a string (may be empty string \"\")",
            })

    if "escalation" in raw:
        v = raw["escalation"]
        if not isinstance(v, str) or v not in CANONICAL_ESCALATIONS:
            errors.append({
                "code": "INVALID_ENUM",
                "field": "escalation",
                "message": f"`escalation` must be one of {sorted(CANONICAL_ESCALATIONS)}",
            })

    if "actions" in raw:
        v = raw["actions"]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "actions",
                "message": "`actions` must be a list of strings (list[str])",
            })

    if "confidence" in raw:
        v = raw["confidence"]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            errors.append({
                "code": "TYPE_MISMATCH",
                "field": "confidence",
                "message": "`confidence` must be a float in [0.0, 1.0] (booleans and strings rejected)",
            })
        else:
            fv = float(v)
            if not math.isfinite(fv) or fv < 0.0 or fv > 1.0:
                errors.append({
                    "code": "OUT_OF_RANGE",
                    "field": "confidence",
                    "message": f"`confidence`={v!r} out of valid range [0.0, 1.0]",
                })

    return (len(errors) == 0), errors


def _build_error_payload(
    *,
    mode: str,
    engine: str,
    error_type: str,
    reason: str,
    fault: dict[str, Any],
    provenance: dict[str, str],
    llm_calls: int,
    llm_latency_ms: float,
    errors: list[dict[str, Any]] | None = None,
    raw_draft: Any = None,
    raw_text: str | None = None,
) -> dict[str, Any]:
    return {
        "schema": "GUIDE-LIVE-RUN-1",
        "status": "ERROR",
        "error_type": error_type,
        "mode": mode,
        "engine": engine,
        "llm_calls": llm_calls,
        "llm_latency_ms": llm_latency_ms,
        "deterministic_overhead_ms": 0.0,
        "incident": fault,
        "provenance": provenance,
        "raw_candidate": raw_draft,
        "raw_text_preview": raw_text[:500] if isinstance(raw_text, str) else None,
        "errors": errors or [{"code": error_type, "field": "$root", "message": reason}],
        "route_result": {
            "route": "ESCALATE",
            "reason": f"{error_type}: {reason}",
        },
    }


def evaluate_raw_response(
    raw_text_or_dict: str | dict[str, Any],
    fault: dict[str, Any],
    provenance: dict[str, str],
    *,
    engine: str = "r26_v2",
    mode: str = "dry_run",
    llm_calls: int = 0,
    llm_latency_ms: float = 0.0,
) -> dict[str, Any]:
    """Parse, strictly schema-validate, guard, verify, and route a raw LLM response."""
    eng_root = _boot.RELEASE if engine == "r26_v2" else _boot.FROZEN
    eng = _boot.load(root=eng_root, kb_dir=KB_DIR)

    import vnext_source.contracts as contracts  # loaded via a2_bootstrap above
    schema_rules = getattr(contracts, "SCHEMA_VALIDATION_RULES", None)

    if isinstance(raw_text_or_dict, dict):
        raw_draft = raw_text_or_dict
    else:
        try:
            raw_draft = _extract_json_object(raw_text_or_dict)
        except Exception as exc:
            return _build_error_payload(
                mode=mode,
                engine=engine,
                error_type="JSON_PARSE_ERROR",
                reason=f"{type(exc).__name__}: {exc}",
                fault=fault,
                provenance=provenance,
                llm_calls=llm_calls,
                llm_latency_ms=llm_latency_ms,
                raw_text=str(raw_text_or_dict),
            )

    ok_schema, schema_errors = _validate_schema(raw_draft, schema_rules=schema_rules)
    if not ok_schema:
        summary = "; ".join(f"{e['code']}({e['field']}): {e['message']}" for e in schema_errors)
        return _build_error_payload(
            mode=mode,
            engine=engine,
            error_type="SCHEMA_ERROR",
            reason=summary,
            fault=fault,
            provenance=provenance,
            llm_calls=llm_calls,
            llm_latency_ms=llm_latency_ms,
            errors=schema_errors,
            raw_draft=raw_draft,
        )

    t0 = time.perf_counter()
    res = _boot.run_chain(eng, raw_draft, fault, provenance=provenance)
    det_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    guard = res["guard"]
    pre = res["pre"]
    post = res["post"]
    route = res["route"]

    return {
        "schema": "GUIDE-LIVE-RUN-1",
        "status": "OK",
        "mode": mode,
        "engine": engine,
        "llm_calls": llm_calls,
        "llm_latency_ms": llm_latency_ms,
        "deterministic_overhead_ms": det_latency_ms,
        "incident": fault,
        "provenance": provenance,
        "raw_candidate": raw_draft,
        "guarded_candidate": {
            "primary": guard.candidate.primary,
            "support": list(guard.candidate.support),
            "crew": guard.candidate.crew,
            "engineer": guard.candidate.engineer,
            "escalation": guard.candidate.escalation,
            "actions": list(getattr(guard.candidate, "actions", ()) or ()),
            "confidence": guard.candidate.confidence,
        },
        "guard_patches": [
            {
                "source": getattr(p, "source", ""),
                "rule_id": getattr(p, "rule_id", ""),
                "field": getattr(p, "field", ""),
                "old_value": getattr(p, "old_value", None),
                "new_value": getattr(p, "new_value", None),
                "reason": getattr(p, "reason", ""),
            }
            for p in (getattr(guard, "patches", ()) or ())
        ],
        "pre_verification": {
            "overall": getattr(pre, "overall", ""),
            "hard_violations": list(getattr(pre, "hard_violations", ()) or ()),
            "review_flags": list(getattr(pre, "review_flags", ()) or ()),
        },
        "post_verification": {
            "overall": getattr(post, "overall", ""),
            "hard_violations": list(getattr(post, "hard_violations", ()) or ()),
            "review_flags": list(getattr(post, "review_flags", ()) or ()),
        },
        "route_result": {
            "route": getattr(route, "route", ""),
            "reason": getattr(route, "reason", ""),
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run GUIDE end-to-end on a new pipeline incident.")
    ap.add_argument("--engine", choices=("r26_v2", "frozen"), default="r26_v2", help="Deterministic guard engine version.")
    ap.add_argument("--provider", choices=("openai", "anthropic"), default="openai", help="LLM API wire protocol.")
    ap.add_argument("--base-url", default=os.environ.get("GUIDE_BASE_URL", ""), help="API base URL.")
    ap.add_argument("--model", default=os.environ.get("GUIDE_MODEL", "deepseek-chat"), help="Model identifier.")
    ap.add_argument("--api-key", default="", help="API key (or set GUIDE_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY).")
    ap.add_argument("--timeout", type=int, default=60, help="HTTP timeout seconds.")
    ap.add_argument("--fault-type", default="FAULT_LEAK", help="Incident fault class (e.g., FAULT_LEAK, FAULT_RUPTURE, FAULT_HIT, FAULT_EQUIP).")
    ap.add_argument("--severity", type=int, default=5, help="Severity tier 1..5.")
    ap.add_argument("--commodity", default="NATURAL GAS", help="Released commodity.")
    ap.add_argument("--mechanism", default="外部腐蚀", help="Failure mechanism.")
    ap.add_argument("--narrative", default="High-pressure natural gas transmission pipeline leak detected near valve station.", help="Free-text incident narrative.")
    ap.add_argument("--pressure-ratio", type=float, default=None, help="Optional observed operating pressure ratio (0..1).")
    ap.add_argument("--ffs-trigger", action="store_true", help="Flag if fitness-for-service trigger is observed.")
    ap.add_argument("--dry-run", action="store_true", help="Run offline with a sample LLM draft (zero API calls) to verify the full pipeline.")
    args = ap.parse_args(argv)

    # 1. Build canonical work order + 3-state field provenance
    fault: dict[str, Any] = {
        "case_uid": f"LIVE::{args.fault_type}::{int(time.time())}",
        "type": args.fault_type,
        "severity": args.severity,
        "commodity": args.commodity,
        "mechanism": args.mechanism,
        "description": args.narrative[:1500],
    }
    provenance: dict[str, str] = {
        "description": "SOURCE_OBSERVED",
        "commodity": "SOURCE_OBSERVED",
        "type": "PROJECT_DERIVED",
        "severity": "PROJECT_DERIVED",
        "pressure_ratio": "MISSING_UNKNOWN",
        "has_ffs_trigger": "MISSING_UNKNOWN",
    }
    if args.pressure_ratio is not None:
        fault["pressure_ratio"] = args.pressure_ratio
        provenance["pressure_ratio"] = "SOURCE_OBSERVED"
    if args.ffs_trigger:
        fault["has_ffs_trigger"] = True
        provenance["has_ffs_trigger"] = "SOURCE_OBSERVED"

    # 2. Retrieve standard-cited KB grounding context
    kb_ctx = _load_kb_context(args.fault_type, args.severity)
    sys_prompt, usr_prompt = _build_prompts(fault, provenance, kb_ctx)

    mode = "dry_run" if args.dry_run else f"live:{args.provider}:{args.model}"
    llm_latency_ms = 0.0

    # 3. Single-shot structured LLM draft (or offline dry-run)
    if args.dry_run:
        raw_input: str | dict[str, Any] = {
            "primary": "OCC_033",
            "support": ["OCC_029", "OCC_006"],
            "crew": "CREW_EMERGENCY",
            "engineer": "OCC_013",
            "escalation": "CRITICAL" if args.severity >= 5 else "REQUIRED",
            "actions": ["Isolate upstream/downstream valves", "Dispatch emergency containment crew"],
            "confidence": 0.88,
        }
        llm_calls = 0
    else:
        api_key = (
            args.api_key
            or os.environ.get("GUIDE_API_KEY")
            or (os.environ.get("ANTHROPIC_API_KEY") if args.provider == "anthropic" else os.environ.get("OPENAI_API_KEY"))
            or ""
        )
        if not api_key:
            err_out = _build_error_payload(
                mode=mode,
                engine=args.engine,
                error_type="CONFIG_ERROR",
                reason="No API key found. Pass --api-key, set GUIDE_API_KEY, or run with --dry-run.",
                fault=fault,
                provenance=provenance,
                llm_calls=0,
                llm_latency_ms=0.0,
            )
            print(json.dumps(err_out, ensure_ascii=False, indent=2))
            return 2

        base_url = args.base_url or ("https://api.anthropic.com" if args.provider == "anthropic" else "https://api.openai.com/v1")
        t_llm = time.perf_counter()
        llm_calls = 1
        try:
            if args.provider == "anthropic":
                raw_input = _call_anthropic_compatible(base_url, api_key, args.model, sys_prompt, usr_prompt, args.timeout)
            else:
                raw_input = _call_openai_compatible(base_url, api_key, args.model, sys_prompt, usr_prompt, args.timeout)
            llm_latency_ms = round((time.perf_counter() - t_llm) * 1000.0, 2)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError) as exc:
            llm_latency_ms = round((time.perf_counter() - t_llm) * 1000.0, 2)
            err_out = _build_error_payload(
                mode=mode,
                engine=args.engine,
                error_type="API_ERROR",
                reason=f"{type(exc).__name__}: {exc}",
                fault=fault,
                provenance=provenance,
                llm_calls=llm_calls,
                llm_latency_ms=llm_latency_ms,
            )
            print(json.dumps(err_out, ensure_ascii=False, indent=2))
            return 0

    # 4. Strict Schema Gate + GuardPipeline + 3-Valued Verifier + Conservative Router
    output = evaluate_raw_response(
        raw_input,
        fault,
        provenance,
        engine=args.engine,
        mode=mode,
        llm_calls=llm_calls,
        llm_latency_ms=llm_latency_ms,
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
