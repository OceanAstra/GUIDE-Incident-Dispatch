#!/usr/bin/env python3
"""R27 T1 probe: does the pipeline consume any on-duty/resource evidence?

Builds a synthetic (clearly-labelled) work order through the SAME frozen adapter +
prompt builder used for the benchmark, and records what the model would see and what
the guard/verifier can read. No model call. Reads nothing that is not in workcopy/.
"""
from __future__ import annotations
import importlib.util as ilu, json, sys
from pathlib import Path

pkg = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(pkg / "scripts"))
spec = ilu.spec_from_file_location("b", pkg / "scripts" / "a2_bootstrap.py")
b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
b.load()  # registers the in-memory package shims

from vnext_source.input_provenance import WorkOrderAdapter
from vnext_source.grounded_prompt_builder import GroundedPromptBuilder, SINGLE_RAW_SYSTEM

raw = {"order_id": "R27_SYNTHETIC", "phmsa_original": {"dataset": "synthetic", "report_number": "R27-000"},
       "type": "FAULT_LEAK", "severity": 5, "mechanism": "腐蚀", "commodity": "NATURAL GAS",
       "description": "SYNTHETIC PROBE — not a field record."}
wo, prov = WorkOrderAdapter.__new__(WorkOrderAdapter).build() if False else (None, None)
# build() reads self._raw; construct the object the way the package does
a = WorkOrderAdapter.__new__(WorkOrderAdapter)
a.__dict__["_raw"] = raw
wo, prov = a.build()
rendered, rprov = a.render_for_prompt(wo, prov)
pb = GroundedPromptBuilder(wo, prov).build()

out = {
    "synthetic_input": raw,
    "work_order_fields": sorted(wo.keys()),
    "resource_fields_present": [k for k in wo if any(t in k.lower() for t in
                               ("staff", "avail", "on_duty", "headcount", "shift", "capacity", "qualification"))],
    "prompt_render_has_resource_keys": [k for k in rendered if any(t in k.lower() for t in
                               ("staff", "avail", "on_duty", "headcount", "shift", "capacity"))],
    "system_prompt_mentions_staff_or_availability": any(t in SINGLE_RAW_SYSTEM.lower() for t in
                               ("available", "on duty", "headcount", "capacity", "staff")),
    "guarded_models_fields": ["primary", "support", "crew", "engineer", "escalation", "actions", "confidence"],
}
print(json.dumps(out, ensure_ascii=False, indent=2))
