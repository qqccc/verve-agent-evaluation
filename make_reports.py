#!/usr/bin/env python3
"""make_reports.py — 一键把盘上真实审计产物转成脱敏输入，并跑出 reports/ 全部产物

⚠ 只在老大机器上跑（源目录不在仓库里）。跑完后 reports/ 与 data/audits/ 入库，
   别人 clone 下来不需要源目录也能复跑 stability / compare。

做三件事：
  1. sanitize 两份真实审计产物 -> data/audits/*.json（去绝对路径、去费用/计费字段，
     并写下 _sanitized_from 出处与源文件 sha256）
  2. 从 frozen24_ordering_20261203/evaluation_ONLY.json 算两臂等权均分 -> reports/base.json / cand.json
  3. 依次调 evaluator 的四个子命令，产物全部落 reports/

用法：
  python make_data.py   --root "<verve>" --out-dir data      # 先转数据
  python make_reports.py --root "<verve>"                    # 再跑本脚本
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path

import evaluator

ABS_PATH_RE = re.compile(r"[A-Za-z]:\\+[^\"',\s]*|/(?:Users|home)/[^\"',\s]*")
DROP_KEYS = {
    "usage", "cost_CNY_upper", "estimated_offpeak_usd", "invoice_verified",
    "asr_availability_diagnostic", "source_result_pins", "runner_sha256",
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def scrub(obj):
    """递归删掉费用/计费字段，并把任何绝对路径替换成代号指针。"""
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items() if k not in DROP_KEYS}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    if isinstance(obj, str):
        return ABS_PATH_RE.sub("<LOCAL_VERVE_ROOT>/…(path removed)", obj)
    return obj


def copy_audit(src: Path, dst: Path, keep: tuple[str, ...]) -> dict:
    raw = json.loads(src.read_text(encoding="utf-8"))
    out = {k: scrub(raw[k]) for k in keep if k in raw}
    out["_sanitized_from"] = {
        "name": src.name,
        "run": src.parent.name,
        "sha256_of_source": sha256_file(src),
        "removed_fields": sorted(DROP_KEYS & set(raw)),
        "note": "绝对路径与费用/计费字段已剔除；判定与规模数字原样保留，未做任何修改",
    }
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="本地 verve 实验根目录（不进仓库）")
    ap.add_argument("--repo", default=".", help="仓库根（默认当前目录）")
    args = ap.parse_args()

    root = Path(args.root)
    repo = Path(args.repo)
    pilot = root / "rft_boundary_pilot"
    audits = repo / "data" / "audits"
    reports = repo / "reports"
    reports.mkdir(parents=True, exist_ok=True)

    # ---- 1. 两份真实审计产物 -> 脱敏副本 ----
    swap_src = pilot / "boundary_label_swap_20261123" / "summary.json"
    copy_audit(
        swap_src, audits / "boundary_label_swap_summary.json",
        ("status", "units", "same_actual_order", "same_label", "old_choices",
         "swapped_choices", "means", "rows", "responses", "interpretation"),
    )
    sess_src = pilot / "multimodal_draft_candidate_20261123" / "session_report.json"
    copy_audit(
        sess_src, audits / "multimodal_draft_candidate_session_report.json",
        ("status", "responses", "ASR_new_calls", "groups", "candidate_quality",
         "review_behavior", "repeat_rule", "repeat_executed", "repeat_skip_reason",
         "effect_prototype_API_calls", "scope"),
    )
    print(f"[1/3] 脱敏审计副本 -> {audits}")

    # ---- 2. frozen24 两臂等权均分 -> base.json / cand.json ----
    ev = json.loads((pilot / "frozen24_ordering_20261203" / "evaluation_ONLY.json").read_text(encoding="utf-8"))
    arms: dict[str, list[dict]] = {}
    for r in ev:
        arms.setdefault(r["arm"], []).append(r)
    means = {}
    for arm, rows in arms.items():
        valid = [r for r in rows if r["valid"]]
        means[arm] = {
            "score": round(statistics.mean(r["ordering"] for r in valid), 12),
            "n": len(valid),
            "n_rows": len(rows),
            "metric": "ordering (complete-video reward 代理项，见源文件字段名)",
            "mean_h0": round(statistics.mean(r["h0"] for r in valid), 6),
        }
    order = sorted(means)
    (reports / "base.json").write_text(json.dumps({
        "arm": order[0], **means[order[0]],
        "_sanitized_from": {"name": "evaluation_ONLY.json", "run": "frozen24_ordering_20261203",
                            "sha256_of_source": sha256_file(pilot / "frozen24_ordering_20261203" / "evaluation_ONLY.json")},
        "note": "score = 该臂 24 题等权均分（valid 全 24 条），非 8 题开发集口径",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (reports / "cand.json").write_text(json.dumps({
        "arm": order[1], **means[order[1]],
        "_sanitized_from": {"name": "evaluation_ONLY.json", "run": "frozen24_ordering_20261203",
                            "sha256_of_source": sha256_file(pilot / "frozen24_ordering_20261203" / "evaluation_ONLY.json")},
        "note": "score = 该臂 24 题等权均分（valid 全 24 条），非 8 题开发集口径",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[2/3] 两臂均分 -> {means}")

    # ---- 3. 依次跑四个子命令 + 两个真实数字复现 ----
    steps = [
        ("build", ["build", "--tasks", str(repo / "data" / "tasks.jsonl"),
                   "--out", str(reports / "tasks_audited.jsonl")]),
        ("judge", ["judge", "--pairs", str(repo / "data" / "pairs.jsonl"),
                   "--tasks", str(repo / "data" / "tasks.jsonl"),
                   "--rubric", "adjacency",
                   "--out", str(reports / "judgements.jsonl"), "--swap"]),
        ("stability(pipeline)", ["stability",
                                 "--judgements", str(reports / "judgements.jsonl"),
                                 "--swapped", str(reports / "judgements_swapped.jsonl"),
                                 "--out", str(reports / "stability.json")]),
        ("compare(pipeline)", ["compare",
                               "--base", str(reports / "base.json"),
                               "--cand", str(reports / "cand.json"),
                               "--out", str(reports / "compare.json")]),
        ("stability(real 3/16)", ["stability",
                                  "--source", str(audits / "boundary_label_swap_summary.json"),
                                  "--out", str(reports / "stability_boundary_label_swap.json")]),
        ("compare(real 0.050 vs 0.079)", ["compare",
                                          "--source-report", str(audits / "multimodal_draft_candidate_session_report.json"),
                                          "--group", "all", "--base-key", "draft", "--cand-key", "proposal",
                                          "--out", str(reports / "compare_draft_vs_proposal.json")]),
    ]
    print("[3/3] 跑子命令：")
    for name, argv in steps:
        print(f"  $ python evaluator.py {' '.join(argv)}")
        evaluator.main(argv)

    # ---- 自检：产物里不许残留绝对路径 / 密钥形状 ----
    bad = []
    for p in list(reports.glob("*")) + list(audits.glob("*")):
        if p.is_dir():
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if re.search(r"[A-Za-z]:\\Users|/Users/|/home/|sk-[A-Za-z0-9]{8,}", t):
            bad.append(p.name)
    if bad:
        print("SELF-CHECK FAILED:", bad, file=sys.stderr)
        sys.exit(2)
    print("[done] 脱敏自检通过：reports/ 与 data/audits/ 无绝对路径、无密钥形状")


if __name__ == "__main__":
    main()
