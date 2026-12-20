## R27 final offline engine

`src/R27_release/` retains the R26 safety hardening and restores the emergency-crew requirement at severity >= 4. The historical Base and R26 directories and their reported results remain unchanged. The web console and existing live runner retain their historical engine selections; R27 is available through the offline replay entry point.

```sh
python3 -I scripts/replay_r27.py --pkg . --version r27 --out /tmp/guide_r27_replay.csv
```

The 219 archived candidates comprise 60 RQ1 outputs, 99 parsed R24 outputs and 60 R25 locked fixtures; they are not 219 independent incidents. R27 restores strict P5 compliance (11 to 0 versus R26), retains 22/22 boundary outcomes and has identical routing to R26 on the 219 candidates. Seven candidates retain hard violations under R27's own verifier (P4: 1; P7: 6). Historical mechanism comparisons use their original evaluation configuration. Archived evidence and limitations are in `data/evaluation/R27/`.


Integration check: all 219 replay rows matched the supplied final-validation CSV in every column except the version label (now r27). Original validation scripts are archived as supplied; some expect a workcopy with R27 installed at the historical R26 path. Use the explicit replay entry point above for this repository. Original reports and logs remain in the author result packages. No new LLM calls were made.
