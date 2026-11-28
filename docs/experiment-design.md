# Experiment Design

VERVE is an ongoing research project on evaluating video ordering agents. It studies whether an agent that receives shuffled video segments and produces a complete ordering can make ranking modifications that genuinely help, rather than edits that only look plausible locally.

## Research Question

Do ranking modifications that appear locally plausible actually improve the end-to-end score under the task scorer? The project explicitly examines the gap between locally plausible edits and their actual end-to-end utility.

## Evaluation Pipeline

The evaluation workflow consists of the following stages:

1. Initial ordering: the agent constructs a complete ordering from visual evidence, segment-level ASR, and task descriptions.
2. Candidate modification: a concrete ranking edit (for example, moving or swapping adjacent segments) is proposed.
3. Local review: the modification is audited for local plausibility.
4. End-to-end utility evaluation: the modified ordering is rescored by the task scorer to measure actual effect.
5. Input-order swaps: the same underlying content is presented in different input orders to test robustness of conclusions.
6. Repeated runs: experiments are repeated to check stability of the observed effects.

## Status and Claims

- This is an ongoing research project; results are preliminary.
- Reliable self-improvement / RSI has **not** been demonstrated by this work.
- RFT (reinforcement fine-tuning) and multimodal fine-tuning have **not** started.
- No claim is made about production deployment, SLA, or generalization to unseen sources.

## Data Boundaries

This repository contains documentation, evaluation scaffolding, and sanitized examples only. It does not contain private videos, task materials, credentials, local paths, model weights, or unpublished experimental artifacts.
