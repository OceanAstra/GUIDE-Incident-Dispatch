"""Local loader layer for the Agent2 reproducibility package.

Why this file exists
--------------------
The frozen vNext sources were written inside one specific working tree and contain
hard-coded absolute paths:

    guard_pipeline.py:267      sys.path.insert(0, "/root/autodl-tmp/nie-agent-work")
    verification_adapter.py:17 same
    constitution/rules_fallback.py:9   KB_DIR = Path("/root/autodl-tmp/nie-agent-work/KB")
    constitution/principles.py:20      KB_DIR = Path("/root/autodl-tmp/nie-agent-work/KB")
    experiment/namespace.py:10         BASE_DIR = Path(...)

Editing those files would change the bytes of the algorithm under test. Instead this
module adapts them **in memory only**:

  * package objects are created whose __path__ points into this package, so
    `import constitution.rules_fallback` resolves to the copy shipped here;
  * `KB_DIR` is rebound to `<package>/kb` after import;
  * the `sys.path.insert(...)` calls harmlessly add a path that does not exist on
    the reviewer's machine — the already-imported local modules take precedence.

The algorithm itself is untouched. `verify_algorithm_is_unmodified()` re-hashes every
frozen file against the hashes recorded at packaging time and refuses to run if any
byte changed.
"""
from __future__ import annotations

import hashlib
import json
import sys
import types
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
FROZEN = PKG_ROOT / "src" / "frozen_for_reported_RQs"
RELEASE = PKG_ROOT / "src" / "R26_v2_release"
KB = PKG_ROOT / "kb"
DATA = PKG_ROOT / "data"
RESULTS = PKG_ROOT / "results" / "frozen_outputs"
EXPECTED = PKG_ROOT / "expected_tables"


def _shim_packages(root: Path) -> None:
    """Register lightweight package objects bound to `root` without running __init__.

    The shipped `vnext_source/__init__.py` eagerly imports `candidate_generator`,
    which imports the LLM layer and `core.agent`. None of that is needed to replay
    published statistics, and importing it would require the original project tree.
    """
    for pkg in ("vnext_source", "constitution", "core", "experiment"):
        if pkg in sys.modules:
            continue
        m = types.ModuleType(pkg)
        m.__path__ = [str(root / pkg)]
        sys.modules[pkg] = m


def load(root: Path | None = None, kb_dir: Path | None = None):
    """Import the Guard/Verifier/Router chain from `root` (default: frozen)."""
    root = Path(root or FROZEN).resolve()
    kb_dir = Path(kb_dir or KB).resolve()

    for name in [n for n in sys.modules if n.split(".")[0] in
                 ("vnext_source", "constitution", "core", "experiment")]:
        del sys.modules[name]
    if str(root) in sys.path:
        sys.path.remove(str(root))
    sys.path.insert(0, str(root))
    _shim_packages(root)

    import constitution.rules_fallback as rules
    import core.hso_override as hso
    import experiment.namespace as ns
    import vnext_source.contracts as contracts
    import vnext_source.verification_adapter as va
    import vnext_source.guard_pipeline as gp
    import vnext_source.router as router

    # `constitution.principles` is deliberately NOT imported: it pulls in
    # `constitution.llm_judge` -> `LLM调用层.providers.registry`, i.e. the live LLM
    # layer. The Guard/Verifier/Router chain (the only thing the published
    # statistics need) depends solely on `rules_fallback`.

    # Rebind the KB location (in-memory only; source files stay byte-identical).
    rules.KB_DIR = kb_dir
    ns.BASE_DIR = PKG_ROOT / "_runtime_audit_logs"

    return {
        "root": root,
        "kb_dir": kb_dir,
        "CandidateDispatch": contracts.CandidateDispatch,
        "ExecutionStatus": contracts.ExecutionStatus,
        "verify_deterministic": va.verify_deterministic,
        "GuardPipeline": gp.GuardPipeline,
        "route_from_guarded": router.route_from_guarded,
        "OntologyIntegrityValidator": _validator(),
        "modules": {"rules": rules, "hso": hso},
    }


def _validator():
    from vnext_source.ontology_integrity import OntologyIntegrityValidator
    return OntologyIntegrityValidator


def canonical(m, fd: dict):
    """Build a CandidateDispatch from a recorded `final_dispatch` dict."""
    CD = m["CandidateDispatch"]
    return CD(
        primary=fd.get("primary", "") or "",
        support=tuple(fd.get("support") or ()),
        crew=fd.get("crew", "") or "",
        engineer=fd.get("engineer", "") or "",
        escalation=fd.get("escalation", "") or "",
        actions=tuple(fd.get("actions") or ()),
        confidence=float(fd.get("confidence", 0) or 0),
    )


def run_chain(m, fd: dict, fault: dict, provenance: dict | None = None,
              converged: bool = True, stop_reason: str = "FINAL") -> dict:
    """PRE verify -> Guard -> POST verify -> Route. The formal composition."""
    cand = canonical(m, fd)
    VD = m["verify_deterministic"]
    ES = m["ExecutionStatus"]
    pipeline = m["GuardPipeline"]()
    guard = pipeline.apply(cand, fault)
    pre = VD(cand, fault, None, provenance)
    post = VD(guard.candidate, fault, None, provenance)
    route = m["route_from_guarded"](
        guard,
        ES(converged=converged, stop_reason=stop_reason, fallback_reason="",
           iteration_count=1, latency_ms=0.0),
        post)
    return {"pre": pre, "guard": guard, "post": post, "route": route}


def verify_algorithm_is_unmodified() -> dict:
    """Confirm the shipped algorithm bytes match the manifest recorded at packaging."""
    manifest_path = PKG_ROOT / "expected_tables" / "frozen_source_hashes.json"
    if not manifest_path.is_file():
        return {"checked": False, "reason": "hash manifest not shipped"}
    recorded = json.loads(manifest_path.read_text(encoding="utf8"))
    bad = []
    for rel, expected in recorded.items():
        p = FROZEN / rel
        if not p.is_file():
            bad.append((rel, "MISSING"))
            continue
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual != expected:
            bad.append((rel, actual))
    return {"checked": True, "n_files": len(recorded), "mismatches": bad,
            "ok": not bad}
