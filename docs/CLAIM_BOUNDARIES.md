# Research evidence and interpretation

GUIDE combines grounded generation, deterministic repair and evidence-aware verification. The following results describe the tested configurations and support reproducible interpretation.

| Evidence | Interpretation |
|---|---|
| Enforcement | Supported repair paths (P2, P5 and conditional P1) resolve observed violations with traceable edits and no additional LLM calls. P4 supports detection and conditional repair. |
| Factorial study | 99/120 outputs parsed; the overall failure metric includes all 120 attempts. Both independent prompt-factor contrasts had Holm p = 1.0. |
| Missing evidence | 60/60 incomplete cases entered REVIEW; synthetic telemetry resolved unknown P1/P7 checks in 30/30 cases. |
| Boundary safety | The hardened version passed 22/22 boundary, 9/9 isolation and 219/219 replay checks. |
| Model comparisons | MiniMax-M3 supplies the main evidence. DeepSeek-V4.1-Flash-1017 supplies the factorial study. Claude Haiku-4 supplies supplementary direct generation and judging; historical B/C entries reuse MiniMax evidence. MiniMax-M2.7 has 13/8/1 parsed outputs, with P2-only checks for A/B. These configurations have different evaluation coverage. |
| Timing | 0.945 ms is median local post-processing, excluding remote inference and network latency. |
| Evaluation scope | Rule-derived expected roles measure agreement with encoded policies. Independent expert assessment of dispatch quality remains a separate evaluation objective. |
| Version traceability | Main results belong to the base version; boundary regressions belong to the hardened version. |

Human dispatchers retain final command authority. The tests quantify performance on the specified rules and cases. Operational approval requires dispatcher review of site-specific evidence.
