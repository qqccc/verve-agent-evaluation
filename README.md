# VERVE Agent Evaluation

Research-in-progress experiments on evaluating whether an agent can reliably identify ranking modifications that improve end-to-end video ordering outcomes.

## Scope

VERVE studies video ordering tasks in which an agent receives shuffled segments and produces a complete ordering. The project focuses on the gap between locally plausible edits and their actual end-to-end utility under the task scorer.

![Three evidence questions](assets/relation-types.svg)

The workflow separates three evidence questions — what a claim's content shows, when a segment occurs, and whether two segments are adjacent — and keeps each one answerable on its own. This separation is what later makes the two review types comparable.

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

## Local Serving Engineering Experiment

A CUDA Graph vs. eager decoding experiment was conducted on a fixed local workload.

![CUDA Graph local-serving decision](assets/cuda-graph-decision.svg)

On a fixed Qwen3-0.6B local workload, CUDA Graph replay reached a 4.074× geometric-mean throughput ratio across four workload cells with all 384 measurement requests completing, at +57 MiB whole-card session memory. Because some TTFT P95 conditions exceeded their predefined thresholds, the fallback criterion was not fully met and the default execution mode therefore remained eager.

## Status and Boundaries

- This is an ongoing research project.
- It does not claim that reliable self-improvement or RSI has been proven.
- RFT and multimodal fine-tuning have not started.
- No claim is made about production deployment, SLA, or generalization to unseen sources.

## Repository Plan

This public repository will contain project documentation, reproducible evaluation scaffolding, and sanitized examples only.

It will not contain private videos, task materials, credentials, local paths, model weights, or unpublished experimental artifacts.
