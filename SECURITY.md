# Security & Operational Scope Policy

## Operational Scope
GUIDE (*Grounded, Uncertainty-aware Incident Dispatch with Enforcement*) is an **advisory decision-support framework** for oil and gas pipeline incident dispatch. It generates structured dispatch proposals paired with deterministic safety checks (`GuardPipeline`), three-valued verification (`P1–P7`), and conservative routing (`REVIEW` whenever required telemetry is absent). Human dispatchers always retain final command authority.

## Supported Versions

| Version | Tree | Status |
|---|---|---|
| Hardened (`R26 v2`) | `src/R26_v2_release/` | Recommended for interactive evaluation and boundary safety testing |
| Base (`frozen vNext`) | `src/frozen_for_reported_RQs/` | Preserved unchanged for historical paper reproducibility |

## Reporting a Vulnerability or Safety Edge Case
If you discover a safety-rule bypass, schema-validation issue, or data-privacy concern:
1. Open a private security advisory on GitHub or contact the corresponding author (`yb-plxx@lzcu.edu.cn`).
2. Include the minimal input JSON, engine version (`frozen` or `r26_v2`), observed route, and expected route.
3. Please do not commit live API keys or proprietary operator telemetry into public issues or pull requests.
