# Local Serving Engineering Experiment: CUDA Graph vs. Eager

A local serving engineering experiment was conducted to compare CUDA Graph replay against eager decoding for a fixed model configuration. This document summarizes the experiment design and outcome at the level of detail appropriate for public disclosure. It contains no private task materials, internal paths, credentials, or unpublished performance numbers.

![CUDA Graph local-serving decision](../assets/cuda-graph-decision.svg)

## Setup

- Model configuration: a fixed Qwen3-0.6B configuration, served locally.
- Workload: a fixed local workload, identical across both execution modes.
- Compared modes: CUDA Graph replay versus standard eager decoding.
- Execution modes were evaluated on the same machine under the same serving configuration, differing only in graph execution.

## Predefined Evaluation Criteria

Before running the comparison, the following threshold categories were fixed in advance:

- Throughput: must improve measurably over eager decoding.
- Latency: end-to-end latency and time-to-first-token (TTFT) must stay within predefined bounds.
- Memory: memory overhead introduced by graph capture and replay must remain acceptable.
- Failure handling: any replay failure or degraded output must be caught by predefined fallback criteria.

## Outcome

- CUDA Graph replay improved throughput in the tested setup.
- Some TTFT conditions did not meet all predefined thresholds.
- No criterion justified switching the default execution mode.

## Decision

The default execution mode therefore remained eager. CUDA Graph replay was not adopted as the default. This decision was made by the predefined fallback criteria rather than by post-hoc judgment.

## Scope Notes

- This was a fixed, single-configuration local experiment; conclusions do not generalize to other models, hardware, or serving stacks.
- The result is recorded as an engineering decision within the evaluation pipeline, not as a claim about model capability.
