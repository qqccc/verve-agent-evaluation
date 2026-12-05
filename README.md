# VERVE Agent Evaluation

Research-in-progress experiments on evaluating whether an agent can reliably identify ranking modifications that improve end-to-end video ordering outcomes.

## Scope

VERVE studies video ordering tasks in which an agent receives shuffled segments and produces a complete ordering. The project focuses on the gap between locally plausible edits and their actual end-to-end utility under the task scorer.

![Three evidence questions](assets/relation-types.svg)

The workflow separates three evidence questions — what a claim's content shows, when a segment occurs, and whether two segments are adjacent — and keeps each one answerable on its own. This separation is what later makes the two review types comparable.

## Current Evaluation Evidence

The figure below compares four decision policies on the same 28 historically development-exposed tasks with frozen proposals. It is an internal robustness check, not an independent future-generalization result.

![Policy validation on 28 tasks](assets/policy-validation-28-tasks.svg)

The indiscriminate “accept all” policy has the highest mean in this cohort, but it is not a selective self-correction policy. The cross-task acceptor changes outcome under a grouping and threshold sensitivity check; therefore, deployment and same-batch threshold tuning are currently paused.

## Strategy Audit: What Failed and Why

![Strategy audit map](assets/strategy-audit-map.svg)

These branches use different cohorts and baselines, so they are deliberately not presented as one continuous optimization curve. The purpose is to document both observed gains and negative findings: information enrichment improved the historical development comparison, while candidate-review policies either accepted harmful changes or became overly conservative. No figure claims independent generalization, proven reliable self-improvement, or production readiness.

## Current Work

- Constructing strong initial orderings from visual evidence, segment-level ASR, and task descriptions.
- Freezing candidate modifications and auditing the workflow from proposal to evaluation.
- Comparing local adjacency review with end-to-end modification-utility review.
- Testing reproducibility through input-order swaps and repeated runs.

![Evaluation workflow overview](assets/evaluation-flow.svg)

The evaluation runs as a frozen four-stage flow: a baseline ordering and a candidate edit are fixed first, both are then judged by two separate reviews (edge-level plausibility vs. end-to-end utility), and only afterwards is an outcome recorded. Because predictions never change during review, the two review types can be compared fairly.

## Controlled Observation

![Observed effect of adding ASR](assets/asr-ablation-result.svg)

Adding segment-level ASR to the frozen visual-only workflow was evaluated on 24 development tasks with equal-weight mean reward. The observed mean rose from 0.048572 to 0.097206 (+0.048634), with 20 tasks improving and 4 decreasing. The figure reports a development-set observation only and does not establish independent generalization or reliable self-improvement.

## Local Serving and Cost Boundary

A lightweight Qwen3-0.6B model was deployed locally for controlled inference-serving experiments. This removes per-request cloud API charges for the evaluated local workflow and provides a test bed for GPU-efficiency work.

![CUDA Graph local-serving decision](assets/cuda-graph-decision.svg)

A CUDA Graph versus eager comparison showed higher decode throughput under fixed workloads, but TTFT stability did not meet all pre-defined acceptance criteria. The default therefore remains eager. This is an engineering evaluation rather than a claim of production readiness or measured end-to-end cost savings.

## Status and Boundaries

- This is an ongoing research project.
- It does not claim that reliable self-improvement or RSI has been proven.
- RFT and multimodal fine-tuning have not started.
- No claim is made about production deployment, SLA, or generalization to unseen sources.

## Repository Plan

This public repository will contain project documentation, reproducible evaluation scaffolding, and sanitized examples only.

It will not contain private videos, task materials, credentials, local paths, model weights, or unpublished experimental artifacts.

## Runnable Evaluation Scaffold (four stages)

The evaluation is implemented as four fixed stages that pass **artifacts** to each other, never
mutable state, so any single stage can be re-run on its own. Everything below runs on the Python
standard library only — no third-party dependencies, no API keys.

```
evaluator.py          # build / judge / stability / compare
data/tasks.jsonl      # 26 task rows (sanitized)
data/pairs.jsonl      # 1000 preference pairs (sanitized)
data/audits/*.json    # sanitized copies of two real audit artifacts (see Calibers below)
data/build_stats.json # how much was converted, what was dropped, and why
reports/*.json(l)     # committed outputs — these are the evidence
tests/                # unittest, 21 cases
```

### Design points

1. **Frozen four stages**: build/audit → pairwise judging → swap-consistency check → outcome
   comparison. Stages exchange files only, so a single stage is re-runnable and inspectable.
2. **Two review channels compared**: a deterministic rule channel (`rule_judge`, pluggable
   rubrics) and an LLM-as-Judge adapter (`build_llm_judge`, signature kept, deliberately not
   wired to any API). Where the two disagree is reviewer noise, used as a ceiling on later claims.
3. **Swap-consistency is a first-class output**: `judge --swap` produces the swapped-position
   re-judgement itself, so `stability` never depends on a hand-made file. A missing `--swapped`
   is now a hard error instead of a silently empty report.
4. **Position caliber vs. actual-order caliber are reported separately**: agreeing on the A/B
   *letter* is not the same as preferring the same *ordering*. Every stability report carries both.
5. **Negative results stay in the repo**: comparisons that lose are written to `reports/` as
   evidence that the method does not help on this data, not deleted.

### Quick start

```bash
pip install -r requirements.txt   # no-op on purpose: standard library only

python evaluator.py build   --tasks data/tasks.jsonl --out reports/tasks_audited.jsonl   # --leak-threshold 0.5

python evaluator.py judge   --pairs data/pairs.jsonl --tasks data/tasks.jsonl \
                            --rubric adjacency --out reports/judgements.jsonl --swap

python evaluator.py stability --judgements reports/judgements.jsonl \
                              --swapped reports/judgements_swapped.jsonl --out reports/stability.json

python evaluator.py compare --base reports/base.json --cand reports/cand.json --out reports/compare.json

# one-shot reproduction of the two real audit numbers (inputs are committed in data/audits/)
python evaluator.py stability --source data/audits/boundary_label_swap_summary.json \
                              --out reports/stability_boundary_label_swap.json
python evaluator.py compare   --source-report data/audits/multimodal_draft_candidate_session_report.json \
                              --group all --base-key draft --cand-key proposal \
                              --out reports/compare_draft_vs_proposal.json

python -m unittest discover tests -v
```

Swapping the scorer or the reviewer is a one-function change: add a rubric to `RUBRICS`
(`format` / `keyword` / `adjacency` ship today), or implement the callable returned by
`build_llm_judge(model)`.

`make_data.py` and `make_reports.py` regenerate `data/` and `reports/` from the local experiment
directories. They need those directories and are **not** run by CI; the sanitized outputs they
produce are committed, so a clone reproduces everything without the sources.

### Results already produced

Every number here comes from a file in this repository; the paths are recorded in each report's
`sources` field and in `data/build_stats.json`.

- **Leak audit**: 0 of 26 tasks leak the reference order at the default threshold 0.5
  (max coverage 0.1818). The 2 `kit-*` rows have no published reference order and are recorded as
  `answer_empty` rather than scored — see `reports/tasks_audited.jsonl`.
  A related causal control exists in the notebook record: the prose version of one task's overview
  scored 1.0, and after rewriting it into an unordered event list the comparison arm dropped to 0.10
  (0.1002; the second shuffled-list arm reached 0.1852). These are **separate comparison arms**, not
  the same agent re-scored, so the effect is stated at arm level, not as a per-agent before/after.
- **Discriminability of the preference set**: of 187 strict (non-tie) same-task ordering pairs,
  41 (21.9%) have identical H0 prior hits yet different reference rewards
  (`same_h0_different_reward_pairs: 41`, cross-checked against
  `full_order_preferences_20261123/summary.json` and recomputed from the pair files — see
  `data/build_stats.json`, `cross_check_vs_summary.all_match: true`). The deterministic adjacency
  rule channel leaves 10 of the 187 as ties and agrees with the gold preference on 139 of the 177
  it does decide (78.53%).
- **Position bias (the headline audit)**: after swapping A/B positions, only **3 of 16 units
  (18.75%) kept the same actual ordering**, while **13 of 16 (81.25%) kept the same label**.
  The two calibers differ, and both are reported: label agreement only means the reviewer kept
  pointing at the same letter. Reproduce with
  `stability --source data/audits/boundary_label_swap_summary.json`
  (`consistency_rate_actual: 0.1875`, `consistency_rate_label: 0.8125`). A single judgement is
  therefore not usable as standalone evidence.
- **Effect comparison (negative, kept on purpose)**: candidate proposal **0.050033** vs strong
  first-draft baseline **0.079248** (source values 0.05003312… / 0.07924807…),
  delta **−0.029215**, **over 8 development tasks with equal-weight mean reward — not the 24-task
  cohort**, 4 wins / 0 ties / 4 losses. Reproduce with
  `compare --source-report data/audits/multimodal_draft_candidate_session_report.json`.
- **Second negative comparison (24-task cohort)**: packed-context arm **0.017011** vs
  individual-context arm **0.024649**, delta **−0.007638**, equal-weight mean over 24 tasks
  (`reports/compare.json`, from `frozen24_ordering_20261203/evaluation_ONLY.json`).
- **Pipeline self-check**: the deterministic rule channel is position-invariant by construction, so
  `stability` on `reports/judgements.jsonl` returns 1000/1000 on the actual-order caliber
  (`reports/stability.json`). That is a wiring check, not a model finding — the model-level
  position bias is the 3/16 number above. Within the label caliber, 800 of the agreements are ties
  coming from the `kit-*` pairs: those two tasks ship no published reference order, so the adjacency
  channel degenerates to 0 points on both sides and every such pair is judged a tie. That is a
  property of the data, not a defect of the reviewer — the gold comparison therefore counts only
  the 200 `full_order_preferences` pairs (139 of the 177 it decides).

### Caliber notes (read before quoting any number)

- 3/16 is **same actual order**; 13/16 is **same label**. Do not collapse them into "same verdict".
- 0.050033 vs 0.079248 is an **equal-weight mean over 8 development tasks**, not 24.
- 0.017011 vs 0.024649 **is** a 24-task mean. The two comparisons are different cohorts and must
  not be plotted on one curve.
- The 1.0 → 0.10 (0.1002) prose-vs-shuffled control comes from **separate comparison arms**.
- In the draft/proposal comparison, this repo's `delta` (proposal − draft = −0.029215) is **not** the
  source file's `gain` field (−0.029736), which pairs draft with `reviewed_raw` instead. Both values
  are real and both are carried in `reports/compare_draft_vs_proposal.json`.
- `data/` carries clip-level `sha256` and order IDs instead of material paths; names of real people
  and brands in the source story text are replaced by codes (`PEOPLE_MAP` in `make_data.py`).
  Cost/billing fields (`usage`, `cost_CNY_upper`, `estimated_offpeak_usd`, `invoice_verified`) and
  absolute paths are stripped from `data/audits/` copies.

