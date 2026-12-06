# VERVE Agent Evaluation

A reproducible four-stage evaluation framework (build → judge → stability → compare) for an agent that re-orders video segments. Clone-and-run, standard library only, no API keys — and every committed number is reproducible byte-for-byte.

![CI](https://github.com/qqccc/verve-agent-evaluation/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-green)
![API keys](https://img.shields.io/badge/API%20keys-none-lightgrey)
![Data](https://img.shields.io/badge/data-sanitized-yellow)

## TL;DR

- The evaluation is split into four fixed stages that pass **artifacts**, never mutable state: **build → judge → stability → compare**. Any single stage can be re-run on its own.
- After cloning, `pip install -r requirements.txt` is a deliberate no-op (standard library only) and the four commands in **Quick start** run directly.
- Everything under `reports/` is committed and byte-for-byte reproducible from the sanitized inputs in `data/`; each number below traces to a file there.
- Headline findings: swapping A/B positions leaves only **3 of 16** units with the same actual ordering (position bias), and two candidate-review comparisons that **lose** are kept in the repo on purpose as negative results.

![Four-stage evaluation flow](assets/evaluation-flow.svg)

*What the figure draws: baseline and candidate edit are frozen first, two separate reviews (edge-level plausibility vs. end-to-end utility) run on the frozen predictions, and only then is an outcome recorded — so the two review types stay comparable.*

## Design points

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

## Quick start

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

Sanitization of `data/` and `reports/` follows the rules documented in `docs/sanitization.md`
(name codes, path pointers, stripped billing fields, prompt withdrawal). The conversion scripts
that produced the sanitized files are deliberately **not shipped** — a sanitizer embedding its
own mapping table would leak exactly what it sanitizes — so a clone reproduces everything from
the committed sanitized inputs alone.

## Repository layout

```
evaluator.py              # the four subcommands (build / judge / stability / compare); stdlib only — start here
data/                     # sanitized inputs: tasks.jsonl (26 rows), pairs.jsonl (1000 pairs), audits/*.json, build_stats.json
reports/                  # committed outputs — every number in this README traces to a file here
tests/                    # unittest, 25 cases; run with `python -m unittest discover tests -v`
docs/                     # evaluation-protocol.md, experiment-design.md, cuda-graph-experiment.md, sanitization.md
assets/                   # the SVG figures used in this README
examples/                 # one synthetic schema example (not real data)
requirements.txt          # empty on purpose: no third-party dependencies
.github/workflows/ci.yml  # the `ci` workflow: unit tests + four-stage smoke + reproducibility asserts
```

For a 30-second read of the evidence: open `evaluator.py` for the four stages, then the two reports
named in **Results already produced** below (`reports/stability_boundary_label_swap.json`,
`reports/compare_draft_vs_proposal.json`).

## Results already produced

Every number here comes from a file in this repository; the paths are recorded in each report's
`sources` field and in `data/build_stats.json`.

- **Leak audit**: 0 of 26 tasks leak the reference order at the default threshold 0.5.
  After the copyright withdrawal (see `docs/sanitization.md`), 23 prompts are placeholders, so
  the text-level audit is only meaningful for the 3 retained rows — max coverage among them is
  0.1333 (`task18`); the withdrawn rows score 0.0 by construction except for hash-like digit
  substrings, max 0.3333, still far below the 0.5 threshold. The 2 `kit-*` rows have no
  published reference order and are recorded as `answer_empty` rather than scored — see
  `reports/tasks_audited.jsonl`.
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

## Caliber notes (read before quoting any number)

- 3/16 is **same actual order**; 13/16 is **same label**. Do not collapse them into "same verdict".
- 0.050033 vs 0.079248 is an **equal-weight mean over 8 development tasks**, not 24.
- 0.017011 vs 0.024649 **is** a 24-task mean. The two comparisons are different cohorts and must
  not be plotted on one curve.
- The 1.0 → 0.10 (0.1002) prose-vs-shuffled control comes from **separate comparison arms**.
- In the draft/proposal comparison, this repo's `delta` (proposal − draft = −0.029215) is **not** the
  source file's `gain` field (−0.029736), which pairs draft with `reviewed_raw` instead. Both values
  are real and both are carried in `reports/compare_draft_vs_proposal.json`.
- `data/` carries clip-level `sha256` and order IDs instead of material paths; names of real people
  and brands in the source story text are replaced by codes — the name-mapping table is
  deliberately not shipped (rules in `docs/sanitization.md`).
  Cost/billing fields (`usage`, `cost_CNY_upper`, `estimated_offpeak_usd`, `invoice_verified`) and
  absolute paths are stripped from `data/audits/` copies.

## Background: study context & prior notes

The sections below are the repository's earlier documentation, recording the study background and the prior conclusions already drawn.

### Scope

VERVE studies video ordering tasks in which an agent receives shuffled segments and produces a complete ordering. The project focuses on the gap between locally plausible edits and their actual end-to-end utility under the task scorer.

![Three evidence questions](assets/relation-types.svg)

The workflow separates three evidence questions — what a claim's content shows, when a segment occurs, and whether two segments are adjacent — and keeps each one answerable on its own. This separation is what later makes the two review types comparable.

### Current Evaluation Evidence

The figure below compares four decision policies on the same 28 historically development-exposed tasks with frozen proposals. It is an internal robustness check, not an independent future-generalization result.

![Policy validation on 28 tasks](assets/policy-validation-28-tasks.svg)

The indiscriminate “accept all” policy has the highest mean in this cohort, but it is not a selective self-correction policy. The cross-task acceptor changes outcome under a grouping and threshold sensitivity check; therefore, deployment and same-batch threshold tuning are currently paused.

### Strategy Audit: What Failed and Why

![Strategy audit map](assets/strategy-audit-map.svg)

These branches use different cohorts and baselines, so they are deliberately not presented as one continuous optimization curve. The purpose is to document both observed gains and negative findings: information enrichment improved the historical development comparison, while candidate-review policies either accepted harmful changes or became overly conservative. No figure claims independent generalization, proven reliable self-improvement, or production readiness.

### Current Work

- Constructing strong initial orderings from visual evidence, segment-level ASR, and task descriptions.
- Freezing candidate modifications and auditing the workflow from proposal to evaluation.
- Comparing local adjacency review with end-to-end modification-utility review.
- Testing reproducibility through input-order swaps and repeated runs.

![Evaluation workflow overview](assets/evaluation-flow.svg)

The evaluation runs as a frozen four-stage flow: a baseline ordering and a candidate edit are fixed first, both are then judged by two separate reviews (edge-level plausibility vs. end-to-end utility), and only afterwards is an outcome recorded. Because predictions never change during review, the two review types can be compared fairly.

### Controlled Observation

![Observed effect of adding ASR](assets/asr-ablation-result.svg)

Adding segment-level ASR to the frozen visual-only workflow was evaluated on 24 development tasks with equal-weight mean reward. The observed mean rose from 0.048572 to 0.097206 (+0.048634), with 20 tasks improving and 4 decreasing. The figure reports a development-set observation only and does not establish independent generalization or reliable self-improvement.

### Local Serving and Cost Boundary

A lightweight Qwen3-0.6B model was deployed locally for controlled inference-serving experiments. This removes per-request cloud API charges for the evaluated local workflow and provides a test bed for GPU-efficiency work.

![CUDA Graph local-serving decision](assets/cuda-graph-decision.svg)

A CUDA Graph versus eager comparison showed higher decode throughput under fixed workloads, but TTFT stability did not meet all pre-defined acceptance criteria. The default therefore remains eager. This is an engineering evaluation rather than a claim of production readiness or measured end-to-end cost savings.

### Status and Boundaries

- This is an ongoing research project.
- It does not claim that reliable self-improvement or RSI has been proven.
- RFT and multimodal fine-tuning have not started.
- No claim is made about production deployment, SLA, or generalization to unseen sources.

### Repository Plan

This public repository will contain project documentation, reproducible evaluation scaffolding, and sanitized examples only.

It will not contain private videos, task materials, credentials, local paths, model weights, or unpublished experimental artifacts.
