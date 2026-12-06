# Sanitization Rules

This repository ships **sanitized** data only. The rules below are the contract the shipped
`data/` and `reports/` were produced under. They are documented here, in prose, rather than
enforced by a committed conversion script — see "Why no conversion script is shipped" at the end.

## Name mapping (people, titles, brands)

Real names of people, shows, brands, and fictional characters that appear in the source story
text or ASR transcripts are replaced by opaque codes (e.g. `COMEDIAN-A`, `ROBOT-CAT`,
`LATE-NIGHT SHOW`). The substitution:

- matches **longest name first** and uses **word boundaries**, so shorter names cannot damage
  longer ones or ordinary words (a short code never rewrites part of a longer token);
- covers only names actually observed in the 24 task contexts plus the two kit prompts, found
  by a per-file scan of the sources and a second heuristic sweep after conversion;
- is **deliberately not shipped**. The name-mapping table lives outside this repository on the
  local source machine. Publishing it would decode every sanitized prompt back to its real
  people and shows, which is exactly what sanitization exists to prevent.

## Paths and material references

- Absolute filesystem paths (drive-letter paths, the macOS `/Users` and Linux `/home` roots)
  are replaced by the codename pointer `<LOCAL_VERVE_ROOT>/…(path removed)`. No user directory
  names are shipped.
- Media is referenced only by `sha256` digests and clip codes (`C<i>` / `<i>.mp4`). File names,
  URIs, and any other material identifiers from the source machine are stripped.
- `data/audits/` copies record `_sanitized_from` (source file name, run directory name, and the
  source file's `sha256`) so provenance stays checkable without leaking local paths.

## Billing and operational fields

Cost/billing fields are removed from the `data/audits/` copies: `usage`, `cost_CNY_upper`,
`estimated_offpeak_usd`, `invoice_verified`, and similar operational bookkeeping
(`asr_availability_diagnostic`, `source_result_pins`, `runner_sha256`). Judgements and scale
numbers are kept unmodified — sanitization removes metadata, never changes measured outcomes.

## Pre-output self-check

Before any converted file is written, the full output blob is scanned with a secret-shape
pattern (API-key shapes such as `sk-` followed by long alphanumerics, `api`/`key`/`secret`/
`password`/`bearer`/`token` keyword assignments, drive-letter paths, the `/Users` and `/home`
roots, e-mail shapes). **Any hit aborts the conversion** instead of writing the file. CI
re-runs an equivalent scan over the shipped tree (see `.github/workflows/ci.yml`,
"Sanitization guard").

## Prompt copyright handling

The task prompts originally contained story synopses plus per-clip ASR transcripts of real
video material. Even after name sanitization, a full transcript set is close to a substantive
excerpt of copyrighted material, so:

- **23 of 26** rows in `data/tasks.jsonl` carry a placeholder instead of the prompt text
  (`prompt_withdrawn_for_copyright`), pointing at `meta.context_sha256` (or
  `meta.prompt_sha256` for the one kit row whose source pins its prompt file directly).
- **3 rows keep their full prompt** as schema examples: `task16` (representative row with
  dialogue), `task18` (all clips `(no speech)` — the zero-dialogue shape), and `kit-task22`
  (full-on-disk prompt shape from the kit source).
- `answer`, `meta`, and every `sha256` pin are retained for all 26 rows, so verifiability is
  unchanged: anyone holding the original source files can confirm the pinned hashes, and the
  leak-audit semantics stay defined (`build` simply reports coverage 0 for withdrawn prompts).

## Why no conversion script is shipped

The conversion scripts were briefly committed to this repository. They were removed in this
pass because a sanitizer that embeds its own mapping table is the single largest leak in the
system — the scripts would document exactly which real people and shows each task came from.
The rules above are the authoritative description of what was done; the mapping table and the
scripts that used it remain on the local source machine only.
