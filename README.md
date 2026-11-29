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
