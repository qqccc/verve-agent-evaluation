# VERVE Agent Evaluation

Research-in-progress experiments on evaluating whether an agent can reliably identify ranking modifications that improve end-to-end video ordering outcomes.

## Scope

VERVE studies video ordering tasks in which an agent receives shuffled segments and produces a complete ordering. The project focuses on the gap between locally plausible edits and their actual end-to-end utility under the task scorer.

![Three evidence questions](assets/relation-types.svg)

## Current Work

- Constructing strong initial orderings from visual evidence, segment-level ASR, and task descriptions.
- Freezing candidate modifications and auditing the workflow from proposal to evaluation.
- Comparing local adjacency review with end-to-end modification-utility review.
- Testing reproducibility through input-order swaps and repeated runs.

![Evaluation workflow overview](assets/evaluation-flow.svg)

## Controlled Observation

![Observed effect of adding ASR](assets/asr-ablation-result.svg)

The figure reports an equal-weight comparison on 24 development tasks with the same frozen initial-ordering workflow. It is a development-set observation only and does not establish independent generalization or reliable self-improvement.

## Local Serving Engineering Experiment

A CUDA Graph vs. eager decoding experiment was conducted on a fixed local workload.

![CUDA Graph local-serving decision](assets/cuda-graph-decision.svg)

- Compared CUDA Graph replay and eager decoding for a fixed Qwen3-0.6B configuration.
- Used predefined throughput, latency, memory, and failure thresholds.
- CUDA Graph improved throughput in the tested setup, but some TTFT conditions did not meet all thresholds.
- The default execution mode therefore remained eager.

## Status and Boundaries

- This is an ongoing research project.
- It does not claim that reliable self-improvement or RSI has been proven.
- RFT and multimodal fine-tuning have not started.
- No claim is made about production deployment, SLA, or generalization to unseen sources.

## Repository Plan

This public repository will contain project documentation, reproducible evaluation scaffolding, and sanitized examples only.

It will not contain private videos, task materials, credentials, local paths, model weights, or unpublished experimental artifacts.
