# Evaluation Protocol

## Two different questions

This project treats two questions as distinct problems rather than one:

- **Edge-level plausibility**: whether a modification to a single local edge in the ordering looks plausible on its own.
- **End-to-end utility**: whether the whole modified ordering actually improves the final outcome relative to the baseline.

A modification that passes the first question may still fail the second. The two reviews use different criteria and are kept separate.

## Fair comparison

When the two review types are compared, the baseline, the candidate, the evidence available to the reviewer, and the compute/interaction budget are held identical across both arms. The only difference between arms is the review criterion itself.

## Frozen predictions

Predictions are frozen before evaluation: the baseline and candidate orderings are fixed first, then the evaluation procedure judges them. The evaluator never modifies a prediction mid-review, and outcomes are recorded only after the full review completes.

## Scope and claims

This is an experimental design document. It does not demonstrate that reliable self-improvement, generalization, or performance improvement has been achieved. No evaluation results are reported in this document; the committed, byte-for-byte reproducible results live in `../reports/` and are summarized in the top-level README.

## Figures

![Three evidence questions](../assets/relation-types.svg)

![Two evaluation questions](../assets/evaluation-comparison.svg)


![Evaluation workflow overview](../assets/evaluation-flow.svg)
