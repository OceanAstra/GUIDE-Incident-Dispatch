"""
Experiment Runner — structured experiment harness with S0 capture and repair strategy execution.

Integrates:
- run_namespace isolation
- Token accounting
- S0 capture/resume
- Structured logging
- Repair strategy execution (none, violation_guided)

Usage:
    runner = ExperimentRunner(run_namespace="pilot_001")

    # Capture S0 for a case
    s0 = runner.capture_s0(work_order)

    # Run repair strategy from S0
    result = runner.run_from_s0(s0, strategy="violation_guided_targeted_replan")

    # Run no-repair baseline
    result = runner.run_from_s0(s0, strategy="none")
"""
import json
import time
import uuid
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional

# Import existing modules (lazy to avoid circular import)
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

# Import audit functions
from feedback.audit import (
    audit_event, get_audit_file,
    audit_plan, audit_classification, audit_caps,
    audit_dispatch, audit_constitution_verify,
    audit_reflection, audit_replan, audit_escalation,
)
from LLM调用层.providers.registry import get_llm_client
from experiment.namespace import set_run_namespace, ensure_namespace_dir, clean_reset


def _sha256(obj) -> str:
    s = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode()).hexdigest()


class ExperimentRunner:
    """
    Manages experiment runs with proper isolation and structured logging.
    """

    def __init__(
        self,
        run_namespace: str = "default",
        enable_verification: bool = True,
        enable_memory: bool = True,
        enable_counterexample: bool = True,
        enable_self_consistency: bool = True,
        enable_dynamic_hso: bool = True,
        replan_limit: int = 2,
        model: str = None,
        model_version: str = None,
    ):
        self.run_namespace = run_namespace
        self.enable_verification = enable_verification
        self.enable_memory = enable_memory
        self.enable_counterexample = enable_counterexample
        self.enable_self_consistency = enable_self_consistency
        self.enable_dynamic_hso = enable_dynamic_hso
        self.replan_limit = replan_limit

        # Model info
        self.model = model or "unknown"
        self.model_version = model_version or "unknown"

        # Set up namespace
        set_run_namespace(run_namespace)
        ensure_namespace_dir()

        # Token tracking
        self._llm_client = None
        self._token_stats = {
            "total_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_tokens": 0,
        }

        # Per-case records
        self._case_records = []

    @property
    def llm_client(self):
        if self._llm_client is None:
            self._llm_client = get_llm_client()
        return self._llm_client

    def _get_source_version_hash(self) -> str:
        """Get source version hash from manifest if available."""
        manifest_file = Path("/root/autodl-tmp/nie-agent-work/experiment_artifacts/SOURCE_VERSION_MANIFEST.json")
        if manifest_file.exists():
            with open(manifest_file) as f:
                manifest = json.load(f)
            return manifest.get("manifest_sha256", "unknown")
        return "unknown"

    def _record_tokens(self, call_index: int, input_tokens: int, output_tokens: int, total_tokens: int):
        """Record token usage from an LLM call."""
        self._token_stats["total_calls"] += 1
        if input_tokens is not None:
            self._token_stats["total_input_tokens"] += input_tokens
        if output_tokens is not None:
            self._token_stats["total_output_tokens"] += output_tokens
        if total_tokens is not None:
            self._token_stats["total_tokens"] += total_tokens

    def _update_llm_stats(self):
        """Sync token stats from LLM client."""
        try:
            stats = self.llm_client.get_token_stats()
            if stats:
                self._token_stats.update(stats)
        except:
            pass

    def capture_s0(self, work_order: dict) -> dict:
        """
        Capture frozen S0 from a single run of the agent.

        This runs the full pipeline once and captures the initial state
        (before any repair attempts).
        """
        # Lazy imports to avoid circular dependency
        from core.agent import run_dispatch
        from experiment.namespace import clean_reset, ensure_namespace_dir
        from experiment.s0 import capture_s0 as _capture_s0_impl

        # Clean namespace first for fresh capture
        clean_reset(self.run_namespace)
        ensure_namespace_dir()

        run_id = str(uuid.uuid4())
        case_id = work_order.get("order_id", f"CASE_{run_id[:8]}")

        # Track timing
        start_time = time.time()

        # Run the agent
        result = run_dispatch(
            work_order,
            interactive=False,
            replan_limit=0,  # No repair - capture initial state only
        )

        # Extract initial state
        initial_plan = result.get("plan", {})
        initial_dispatch = result.get("dispatch", {})
        initial_verification = result.get("constitution_result", {})
        initial_classification = result.get("classification", {})
        initial_caps = result.get("caps", [])
        violated_principles = initial_verification.get("failed", [])
        memory_context = result.get("memory_context", {})

        # Config snapshot
        config_snapshot = {
            "enable_verification": self.enable_verification,
            "enable_memory": self.enable_memory,
            "enable_counterexample": self.enable_counterexample,
            "enable_self_consistency": self.enable_self_consistency,
            "enable_dynamic_hso": self.enable_dynamic_hso,
            "replan_limit": 0,
            "model": self.model,
            "model_version": self.model_version,
        }

        # Get model info from LLM client
        try:
            provider_name = self.llm_client.provider.provider_name
            self.model = provider_name
        except:
            pass

        # Capture S0
        s0 = _capture_s0_impl(
            case_id=case_id,
            work_order=work_order,
            initial_plan=initial_plan,
            initial_dispatch=initial_dispatch,
            initial_verification=initial_verification,
            violated_principles=violated_principles,
            retrieved_context=memory_context,
            config_snapshot=config_snapshot,
            model=self.model,
            model_version=self.model_version,
            source_version_hash=self._get_source_version_hash(),
            run_namespace=self.run_namespace,
            initial_classification=initial_classification,
            initial_caps=initial_caps,
        )

        latency_ms = int((time.time() - start_time) * 1000)

        # Update token stats
        self._update_llm_stats()

        return s0

    def run_from_s0(
        self,
        s0: dict,
        strategy: str = "none",
        enable_verification: bool = None,
    ) -> dict:
        """
        Run a repair strategy from a frozen S0.

        Strategies:
        - "none": Return S0 state without repair (no replan)
        - "violation_guided_targeted_replan": Current STEP_MAP/MUTATIONS mechanism

        Args:
            s0: Frozen S0 dict
            strategy: Repair strategy to apply
            enable_verification: Override enable_verification (default: self.enable_verification)

        Returns:
            dict with experiment record including all required fields
        """
        # Lazy imports to avoid circular dependency
        from core.agent import run_dispatch
        from experiment.s0 import verify_s0_integrity

        if not verify_s0_integrity(s0):
            raise ValueError(f"S0 integrity check failed for case {s0.get('case_id')}")

        case_id = s0["case_id"]
        work_order = s0["work_order"]

        # Set namespace
        set_run_namespace(self.run_namespace)
        ensure_namespace_dir()

        # Fresh clean start for this run
        clean_reset(self.run_namespace)
        ensure_namespace_dir()

        run_id = str(uuid.uuid4())
        start_time = time.time()

        # Token stats: sync from provider first, then capture baseline
        self._update_llm_stats()
        before_stats = self.llm_client.get_token_stats()

        # Track what we do
        strategy_applied = strategy
        repair_rounds = 0
        initial_violations = s0.get("violated_principles", [])
        resolved_violations = []
        residual_violations = []
        new_violations = []
        patched_steps = []

        if strategy == "none":
            # No repair - return S0 state
            final_dispatch = s0["initial_dispatch"]
            final_verification = s0["initial_verification"]
            escalation_triggered = False

        elif strategy == "violation_guided_targeted_replan":
            # Run repair from FROZEN S0 state - NOT from re-running run_dispatch
            # This is the CORRECT implementation - repair from frozen state
            repair_result = self.run_repair_from_state(s0)

            final_dispatch = repair_result.get("final_dispatch", {})
            final_verification = repair_result.get("final_verification", {})
            escalation_triggered = repair_result.get("escalation", False)
            repair_rounds = repair_result.get("repair_rounds", 0)
            resolved_violations = repair_result.get("resolved_initial_violations", [])
            residual_violations = repair_result.get("residual_violations", [])
            new_violations = repair_result.get("new_violations", [])
            patched_steps = repair_result.get("repair_target_steps", [])

        else:
            raise ValueError(f"Unknown strategy: {strategy}")

        latency_ms = int((time.time() - start_time) * 1000)

        # Compute resolved/residual
        final_failed = final_verification.get("failed", [])
        for v in initial_violations:
            if v in final_failed:
                residual_violations.append(v)
            else:
                resolved_violations.append(v)

        for v in final_failed:
            if v not in initial_violations:
                new_violations.append(v)

        # Token stats delta: AFTER strategy execution
        after_stats = self.llm_client.get_token_stats()
        token_delta = {
            k: after_stats.get(k, 0) - before_stats.get(k, 0)
            for k in ["total_calls", "total_input_tokens", "total_output_tokens", "total_tokens"]
        }

        # Build experiment record
        record = {
            # Identification
            "run_id": run_id,
            "run_namespace": self.run_namespace,
            "case_id": case_id,
            "dataset_name": "pilot_0",
            "dataset_split": "dev",
            "source_version_hash": s0.get("source_version_hash", "unknown"),
            "model": self.model,
            "model_version": self.model_version,

            # S0 reference
            "s0_sha256": s0.get("s0_sha256"),
            "initial_plan": s0.get("initial_plan"),
            "initial_dispatch": s0.get("initial_dispatch"),
            "initial_verification": s0.get("initial_verification"),
            "violated_principles": initial_violations,

            # Repair
            "repair_strategy": strategy_applied,
            "repair_target_steps": patched_steps,
            "repair_rounds": repair_rounds,
            "patched_plan": None,

            # Final state
            "final_dispatch": final_dispatch,
            "final_verification": final_verification,
            "resolved_initial_violations": resolved_violations,
            "residual_violations": residual_violations,
            "new_violations": new_violations,
            "escalation": escalation_triggered,

            # Memory
            "memory_hit": s0.get("retrieved_context", {}).get("recall_source") != "new",
            "memory_source": s0.get("retrieved_context", {}).get("recall_source", "new"),

            # HSO
            "static_hso_triggered": bool(final_dispatch.get("override_reasons")),
            "dynamic_hso_triggered": False,  # Would need to check dynamic rules
            "fault_mapping_triggered": final_dispatch.get("_rule_enforced", False),

            # Cost - per-run delta
            "llm_calls_delta": token_delta.get("total_calls", 0),
            "input_tokens_delta": token_delta.get("total_input_tokens", 0),
            "output_tokens_delta": token_delta.get("total_output_tokens", 0),
            "total_tokens_delta": token_delta.get("total_tokens", 0),
            "token_count_is_estimated": False,

            # Latency
            "latency_total_ms": latency_ms,

            # Outcome
            "final_internal_pass": final_verification.get("overall") == "PASS",
        }

        self._case_records.append(record)
        return record

    def run_pilot_cases(
        self,
        cases: list,
        strategies: list = None
    ) -> list:
        """
        Run a set of cases with specified strategies.

        For each case:
        1. Capture frozen S0
        2. Run each strategy from that S0

        Returns list of all experiment records.
        """
        if strategies is None:
            strategies = ["none", "violation_guided_targeted_replan"]

        all_records = []

        for work_order in cases:
            case_id = work_order.get("order_id", "UNKNOWN")
            print(f"Processing case: {case_id}")

            try:
                # Capture S0
                s0 = self.capture_s0(work_order)

                # Run each strategy
                for strategy in strategies:
                    print(f"  Strategy: {strategy}")
                    record = self.run_from_s0(s0, strategy=strategy)
                    all_records.append(record)

            except Exception as e:
                print(f"  Error: {e}")
                # Log the error case
                all_records.append({
                    "case_id": case_id,
                    "error": str(e),
                    "run_namespace": self.run_namespace,
                })

        return all_records

    def get_records(self) -> list:
        """Get all case records."""
        return self._case_records

    def run_repair_from_state(
        self,
        s0: dict,
        repair_principles: list = None,
        replan_limit: int = None
    ) -> dict:
        """
        Run repair directly from frozen S0 state WITHOUT re-executing initial pipeline.

        This is the CORRECT way to do targeted repair - it starts from the frozen
        initial_plan, initial_dispatch, initial_verification and violated_principles.

        Repair flow:
        1. Use frozen initial_plan (do NOT regenerate)
        2. Use frozen initial_dispatch (do NOT regenerate Candidate-0)
        3. Run Constitution verify on frozen dispatch
        4. For each violated principle -> STEP_MAP -> patch_plan
        5. ActionDecider re-decision with patched plan + prior_criticism
        6. Verify -> Reflect -> next repair round or accept

        Args:
            s0: Frozen S0 dict with initial_plan, initial_dispatch, etc.
            repair_principles: List of principles to repair. Defaults to s0.violated_principles.
            replan_limit: Max repair rounds. Defaults to self.replan_limit.

        Returns:
            dict with experiment record
        """
        from core.agent import run_dispatch
        from constitution.principles import verify as constitution_verify
        from LLM调用层.派工决策步骤.planner import Planner
        from LLM调用层.派工决策步骤.action_decider import ActionDecider
        from LLM调用层.派工决策步骤.reflection_decider import ReflectionDecider
        from LLM调用层.派工决策步骤.escalation import EscalationDecider
        from experiment.s0 import verify_s0_integrity

        if not verify_s0_integrity(s0):
            raise ValueError(f"S0 integrity check failed for case {s0.get('case_id')}")

        case_id = s0["case_id"]
        work_order = s0["work_order"]
        initial_plan = s0["initial_plan"]
        initial_dispatch = s0["initial_dispatch"]
        initial_classification = s0.get("initial_classification", {})
        initial_caps = s0.get("initial_caps", [])
        initial_verification = s0["initial_verification"]
        initial_violations = s0.get("violated_principles", [])
        memory_context = s0.get("retrieved_context", {})

        # Set namespace
        set_run_namespace(self.run_namespace)
        ensure_namespace_dir()

        # Fresh clean start
        clean_reset(self.run_namespace)
        ensure_namespace_dir()

        run_id = str(uuid.uuid4())
        start_time = time.time()

        # Token stats: sync from provider first, then capture baseline
        self._update_llm_stats()
        before_stats = self.llm_client.get_token_stats()

        # Setup repair
        _replan_limit = replan_limit if replan_limit is not None else self.replan_limit
        _repair_principles = repair_principles or initial_violations

        # STEP_MAP: principle -> plan step index (1-based)
        STEP_MAP = {
            "P1": 2,  # 评估风险
            "P2": 1,  # 理解故障
            "P4": 3,  # 查询能力
            "P5": 4,  # 生成派工
            "P7": 3,  # 查询能力（含反例）
        }
        MUTATIONS = {
            "P1": {"goal": "重新评估禁带压约束和安全措施"},
            "P2": {"goal": "重新标注升级要求和应急响应级别"},
            "P4": {"goal": "扩大岗位候选范围，重新匹配能力"},
            "P5": {"goal": "强制指定应急班组"},
            "P7": {"goal": "重新查询并排除有反例的岗位"},
        }

        # Start repair from frozen initial state
        current_plan = dict(initial_plan) if initial_plan else {}
        current_dispatch = dict(initial_dispatch)
        repair_rounds = 0
        resolved_violations = []
        residual_violations = []
        new_violations = []
        patched_steps = []
        escalation_triggered = False
        const_result = None   # will be set after first repair generation

        reflector = ReflectionDecider()
        decider = ActionDecider()
        planner = Planner()
        escalation_decider = EscalationDecider()  # created ONCE, persists across generations

        # Classification from frozen S0 (not from work_order)
        classification = initial_classification

        # ── Round 0: use frozen initial_verification directly ──────────────
        # IMPORTANT: do NOT re-verify initial_dispatch; use the stored verification
        const_result = dict(initial_verification)  # shallow copy

        # Get reflection on frozen state
        reflection = reflector.decide(
            fault=work_order,
            classification=classification,
            plan=current_plan,
            dispatch=current_dispatch,
            constitution_result=const_result,
            memory_context=memory_context,
        )

        # Track generations EXTERNALLY to avoid EscalationDecider double-increment bug
        # replan_limit=2 means max 2 repair dispatch generations
        generation_count = 0

        # Check if frozen state is already acceptable
        if const_result.get("overall") == "PASS" and not reflection.get("escalation_triggered"):
            # Frozen S0 is acceptable - no repair needed
            pass  # proceed to final verification
        else:
            # Frozen state not acceptable → must generate repairs
            # Generate first repair dispatch (generation #1)
            generation_count = 1
            failed_principles = _repair_principles

            # Patch plan for each failed principle
            for pid in failed_principles:
                si = STEP_MAP.get(pid)
                if si and current_plan.get("steps") and si <= len(current_plan["steps"]):
                    current_plan = planner.patch_plan(current_plan, si, MUTATIONS.get(pid, {}))
                    patched_steps.append(f"{pid}→step{si}")

            concern_texts = [c.get("text", "") for c in (reflection or {}).get("concerns", [])]
            prior_criticism = " | ".join(concern_texts) if concern_texts else ""

            current_dispatch = decider.decide(
                work_order,
                caps=initial_caps,
                memory_context=memory_context,
                prior_criticism=prior_criticism,
                plan=current_plan,
            )

            # Verify the newly generated dispatch
            const_result = constitution_verify(current_dispatch, work_order)

            # Get updated reflection for next decision
            reflection = reflector.decide(
                fault=work_order,
                classification=classification,
                plan=current_plan,
                dispatch=current_dispatch,
                constitution_result=const_result,
                memory_context=memory_context,
            )

            # ── Additional generations (2..replan_limit) ───────────────────
            while generation_count < _replan_limit:
                # Check if current state is acceptable
                if const_result.get("overall") == "PASS" and not reflection.get("escalation_triggered"):
                    break

                # Sync external generation count to EscalationDecider before asking
                escalation_decider.note_replan(generation_count)

                escalation_result = escalation_decider.should_replan(
                    const_result, current_dispatch, reflection
                )

                if escalation_result["action"] == "escalate":
                    escalation_triggered = True
                    break
                if escalation_result["action"] != "replan":
                    break

                # Generate next repair dispatch
                generation_count += 1
                failed_principles = escalation_result.get("failed_principles", _repair_principles)

                # Patch plan for each failed principle
                for pid in failed_principles:
                    si = STEP_MAP.get(pid)
                    if si and current_plan.get("steps") and si <= len(current_plan["steps"]):
                        current_plan = planner.patch_plan(current_plan, si, MUTATIONS.get(pid, {}))
                        patched_steps.append(f"{pid}→step{si}")

                concern_texts = [c.get("text", "") for c in (reflection or {}).get("concerns", [])]
                prior_criticism = " | ".join(concern_texts) if concern_texts else ""

                current_dispatch = decider.decide(
                    work_order,
                    caps=initial_caps,
                    memory_context=memory_context,
                    prior_criticism=prior_criticism,
                    plan=current_plan,
                )

                # Verify
                const_result = constitution_verify(current_dispatch, work_order)

                # Get updated reflection
                reflection = reflector.decide(
                    fault=work_order,
                    classification=classification,
                    plan=current_plan,
                    dispatch=current_dispatch,
                    constitution_result=const_result,
                    memory_context=memory_context,
                )

        repair_rounds = generation_count

        # Final verification
        final_verification = constitution_verify(current_dispatch, work_order)
        final_failed = final_verification.get("failed", [])

        for v in initial_violations:
            if v in final_failed:
                residual_violations.append(v)
            else:
                resolved_violations.append(v)

        for v in final_failed:
            if v not in initial_violations:
                new_violations.append(v)

        latency_ms = int((time.time() - start_time) * 1000)

        # Token stats delta: AFTER the repair run
        after_stats = self.llm_client.get_token_stats()
        token_delta = {
            k: after_stats.get(k, 0) - before_stats.get(k, 0)
            for k in ["total_calls", "total_input_tokens", "total_output_tokens", "total_tokens"]
        }

        # Build record
        record = {
            "run_id": run_id,
            "run_namespace": self.run_namespace,
            "case_id": case_id,
            "dataset_name": "diagnostic_pilot",
            "dataset_split": "dev",
            "source_version_hash": s0.get("source_version_hash", "unknown"),
            "model": self.model,
            "model_version": self.model_version,

            # S0 reference - byte-identical to frozen S0
            "s0_sha256": s0.get("s0_sha256"),
            "initial_plan": initial_plan,
            "initial_dispatch": initial_dispatch,
            "initial_verification": initial_verification,
            "violated_principles": initial_violations,

            # Repair - from S0 continuation, not from re-run
            "repair_strategy": "violation_guided_targeted_replan",
            "repair_target_steps": patched_steps,
            "repair_rounds": repair_rounds,

            # Final state
            "final_dispatch": current_dispatch,
            "final_verification": final_verification,
            "resolved_initial_violations": resolved_violations,
            "residual_violations": residual_violations,
            "new_violations": new_violations,
            "escalation": escalation_triggered,

            # Memory (from S0, not re-recalled)
            "memory_hit": memory_context.get("recall_source", "new") != "new",
            "memory_source": memory_context.get("recall_source", "new"),

            # HSO
            "static_hso_triggered": bool(current_dispatch.get("override_reasons")),
            "dynamic_hso_triggered": False,
            "fault_mapping_triggered": current_dispatch.get("_rule_enforced", False),

            # Cost - per-run delta
            "llm_calls_delta": token_delta.get("total_calls", 0),
            "input_tokens_delta": token_delta.get("total_input_tokens", 0),
            "output_tokens_delta": token_delta.get("total_output_tokens", 0),
            "total_tokens_delta": token_delta.get("total_tokens", 0),
            "token_count_is_estimated": False,

            # Latency
            "latency_total_ms": latency_ms,

            # Outcome
            "final_internal_pass": final_verification.get("overall") == "PASS",

            # Provenance - proves we're from S0 continuation
            "_from_frozen_s0": True,
            "_initial_plan_hash": _sha256(initial_plan) if initial_plan else None,
            "_initial_dispatch_hash": _sha256(initial_dispatch) if initial_dispatch else None,
        }

        self._case_records.append(record)
        return record

    def save_records(self, output_path: str = None):
        """Save experiment records to JSON."""
        if output_path is None:
            output_path = get_namespace_path(f"experiment_records_{self.run_namespace}.json")

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(self._case_records, f, ensure_ascii=False, indent=2)

        return output_path
