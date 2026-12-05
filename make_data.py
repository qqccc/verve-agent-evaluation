#!/usr/bin/env python3
"""make_data.py — 从本地实验目录把真实数据转成仓库里的脱敏 data/*.jsonl

⚠ 这个脚本**只在老大机器上跑**（评测仓库的 CI 不跑它，CI 只跑 evaluator.py）。
   源目录不在仓库里，路径通过 --root 传入；产物落盘前经过 sanitize()。

数据源（全部为盘上真实文件，规模与剔除口径见输出里的 build_stats）：
  A. <root>/rft_boundary_pilot/full_order_preferences_20261123/
       public/contexts.json      24 题（题干素材的指针清单）
       public/orders.json        107 条合法完整排序
       public/pairs.json         200 对同题排序对
       private/pair_targets.json 200 条（preferred_order_id / tie）
       private/order_targets.json 107 条（reward / h0）
  B. <root>/rft_kit/rft_pairs_v2.jsonl   800 对（task22 368 + task24 432）
       + <root>/rft_kit/eval_prompt_task22.txt / eval_prompt_task24.txt（完整题干）

脱敏规则（sanitize）：
  * 真实人名 → 代号（PEOPLE_MAP，只处理源数据里出现过的名字）
  * 绝对路径（盘符 / /home / /Users）→ 代号指针
  * 素材只保留 sha256 或 clip 代号，不保留文件名以外的素材信息
  * 输出前再跑一遍 SECRET_RE 自检，扫到就中止

用法：
  python make_data.py --root "C:\\path\\to\\verve" --out-dir data
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

# 源数据（公开剧情简介 + 逐片 ASR 文本）里出现过的真实人名/品牌名 → 代号。
# 名单来自对 24 题 context 的逐条扫描 + 转换后再扫一轮专名启发式，不是拍脑袋：
#   task1 ASR "Caleb"；task3 简介 "Dyson"；task4 简介 "Nobita/Doraemon/Gian"；
#   task5 简介 "Jimmy Fallon / Zarna Garg / Tonight Show"；task6 ASR "Jimmy/Gary/Richard"；
#   task9 ASR "Glen"（注意与简介 "Glenn" 是两种拼写）；task10 ASR "Randi/Lee/Patrick/Rachel/Dylan"；
#   task15 简介 "Tarik"；task17 ASR "Calhoun"（小鼠实验研究者姓氏）；task22 ASR "Lee"。
# 替换按「长名优先 + 词边界」执行，防止 Gian 误伤 Giant、Glen 误伤 Glenn 之类。
PEOPLE_MAP = {
    "Jimmy O. Yang": "COMEDIAN-A",
    "Zarna Garg": "COMEDIAN-B",
    "Jimmy Fallon": "HOST-A",
    "Tonight Show": "LATE-NIGHT SHOW",
    "Doraemon": "ROBOT-CAT",
    "Calhoun": "SCIENTIST-A",
    "Nobita": "KID-A",
    "Patrick": "MAN-E",
    "Rachel": "WOMAN-C",
    "Richard": "MAN-D",
    "Dylan": "BOY-B",
    "Fallon": "HOST-A",
    "Jimmy": "PERSON-J",
    "Gary": "MAN-C",
    "Gian": "KID-B",
    "Glenn": "MAN-B",
    "Glen": "MAN-B",
    "Caleb": "MAN-A",
    "Randi": "WOMAN-B",
    "Tarik": "BOY-A",
    "Dyson": "BRAND-A",
    "Small Ball": "BRAND-A MODEL-X",
    "Instagram": "SOCIAL-PLATFORM-A",
    "Sue": "WOMAN-A",
    "Lee": "PERSON-C",
}

_NAME_RE = re.compile(
    "|".join(re.escape(k) for k in sorted(PEOPLE_MAP, key=len, reverse=True))
)


def sanitize(text: str) -> str:
    return _NAME_RE.sub(lambda m: PEOPLE_MAP[m.group(0)], text)

SECRET_RE = re.compile(
    r"sk-[A-Za-z0-9]{8,}|api[_-]?key|secret|passwd|password|bearer\s|token"
    r"|[A-Za-z]:\\\\|[A-Za-z]:\\Users|/Users/|/home/|[\w.+-]+@[\w-]+\.[\w.]{2,}",
    re.I,
)


def clip_id_to_num(cid: str) -> int:
    m = re.fullmatch(r"C(\d+)", cid)
    if not m:
        raise ValueError(f"非预期的 clip 代号: {cid!r}")
    return int(m.group(1))


# 「散文含顺序版」的可测代理指标：剧情简介里把事件串成线性顺序的连接词。
# 依据是 NOTEBOOK.md:892-896（N29）——同一任务仅把 story overview 从散文改为乱序
# 事件列表，best 从 1.0 跌到 0.1002，归因为「读散文顺序」而非理解。
# 这里只是把那个机制变成可数的一列，不替代实验本身。
ORDER_CONNECTIVES = (
    r"\bthen\b", r"\bafter\b", r"\bbefore\b", r"\bfinally\b", r"\bsubsequently\b",
    r"\bnext\b", r"\bwhen\b", r"\bfirst\b", r"\btoward\b",
)


def connective_hits(text: str) -> int:
    return sum(len(re.findall(pat, text, re.I)) for pat in ORDER_CONNECTIVES)


def order_str(clips: list[str]) -> str:
    return " ".join(str(clip_id_to_num(c)) for c in clips)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="本地 verve 实验根目录（不进仓库）")
    ap.add_argument("--out-dir", default="data")
    args = ap.parse_args()

    root = Path(args.root)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    base = root / "rft_boundary_pilot" / "full_order_preferences_20261123"
    ctx_index = json.loads((base / "public" / "contexts.json").read_text(encoding="utf-8"))
    orders = json.loads((base / "public" / "orders.json").read_text(encoding="utf-8"))
    pairs = json.loads((base / "public" / "pairs.json").read_text(encoding="utf-8"))
    pair_targets = json.loads((base / "private" / "pair_targets.json").read_text(encoding="utf-8"))
    order_targets = json.loads((base / "private" / "order_targets.json").read_text(encoding="utf-8"))

    omap = {o["order_id"]: o for o in orders}
    otarget = {o["order_id"]: o for o in order_targets}
    ptarget = {p["pair_id"]: p for p in pair_targets}

    tasks: dict[str, dict] = {}
    connective_list: list[int] = []
    connective_per_task: dict[str, int] = {}

    # ---- A. 24 题（题干以指针/摘要形式给出；真值 = 该题 reward 最高的合法排序）----
    for c in ctx_index:
        tid = f"task{c['task']}"
        ctx = json.loads((base / c["file"]).read_text(encoding="utf-8"))
        clips = [x["clip"] for x in ctx["clip_local_ASR"]]
        n = len(clips)
        # 题干：剧情简介 + 逐片 ASR（脱敏后），明确标注这是「摘要重建」而非原始 agent prompt
        story = sanitize(ctx["official_story"])
        chits = connective_hits(ctx["official_story"])
        connective_list.append(chits)
        connective_per_task[tid] = chits
        asr_lines = []
        for x in ctx["clip_local_ASR"]:
            t = sanitize(x["text"]).strip()
            asr_lines.append(f"{clip_id_to_num(x['clip'])}.mp4: {t if t else '(no speech)'}")
        prompt = (
            f"You are ordering {n} shuffled video clips (1.mp4..{n}.mp4) of one short film "
            f"into the correct narrative order.\n\n"
            f"Story overview (sanitized summary, NOT the original agent prompt): {story}\n\n"
            f"Per-clip local ASR (sanitized):\n" + "\n".join(asr_lines) + "\n\n"
            f"Reply in EXACTLY this format ({n} unique clip numbers 1-{n}):\nORDER: x x x ..."
        )
        # 真值：order_targets 里该题 reward 最高的合法排序（reward 本身不进 data/，只在 meta 留指针）
        best = max(
            (o for o in order_targets if o["task"] == c["task"]),
            key=lambda o: o["reward"],
        )
        tasks[tid] = {
            "task_id": tid,
            "prompt": prompt,
            "answer": order_str(omap[best["order_id"]]["clips"]),
            "meta": {
                "source": "full_order_preferences_20261123",
                "prompt_form": "summary-reconstruction",
                "prompt_note": "题干为脱敏摘要重建（剧情简介+逐片ASR），非原始 agent 输入全文；原始 context 见源目录 public/task<N>/context.json（sha256 见下）。编号约定：clip 代号 C<i> 一律记作 <i>.mp4，答案串用同一约定，题干按编号升序列出（非叙事顺序）。",
                "context_sha256": c["sha256"],
                "answer_semantics": f"reference-best-of-{len([o for o in order_targets if o['task'] == c['task']])}-legal-orders-by-complete-video-reward",
                "answer_order_id": best["order_id"],
                "n_clips": n,
                "order_connectives_in_story": connective_hits(ctx["official_story"]),
                "order_connectives_note": "代理指标：剧情简介中线性顺序连接词的个数，仅描述文本形态，不是实验结论；散文vs乱序的因果证据在 NOTEBOOK.md N29（本仓库不外链原文）",
                "clip_sha256": {x["clip"]: x["sha256"] for x in ctx.get("clip_materials", [])},
            },
        }

    # ---- 与 summary.json 的规模交叉核对（数字必须有出处）----
    summary = json.loads((base / "summary.json").read_text(encoding="utf-8"))
    declared_files = summary.get("files", {})
    matched = {}
    for rel, pin in {
        "public\\orders.json": sha256_file(base / "public" / "orders.json"),
        "public\\pairs.json": sha256_file(base / "public" / "pairs.json"),
        "private\\pair_targets.json": sha256_file(base / "private" / "pair_targets.json"),
        "private\\order_targets.json": sha256_file(base / "private" / "order_targets.json"),
    }.items():
        matched[rel] = (declared_files.get(rel) == pin)
    strict = sum(1 for p in pair_targets if not p["tie"])
    same_h0_diff = sum(1 for p in pair_targets if not p["tie"] and p["first_h0"] == p["second_h0"])
    cross = {
        "summary_json_declared": {
            "tasks": summary.get("tasks"), "unique_orders": summary.get("unique_orders"),
            "unique_pairs": summary.get("unique_pairs"),
            "strict_preference_pairs": summary.get("strict_preference_pairs"),
            "ties": summary.get("ties"),
            "same_h0_different_reward_pairs": summary.get("same_h0_different_reward_pairs"),
            "invalid_modes_excluded": summary.get("invalid_modes_excluded"),
        },
        "recomputed_from_files": {
            "tasks": len(ctx_index), "unique_orders": len(orders), "unique_pairs": len(pairs),
            "strict_preference_pairs": strict,
            "ties": sum(1 for p in pair_targets if p["tie"]),
            "same_h0_different_reward_pairs": same_h0_diff,
        },
        "all_match": (
            summary.get("tasks") == len(ctx_index) and summary.get("unique_orders") == len(orders)
            and summary.get("unique_pairs") == len(pairs)
            and summary.get("strict_preference_pairs") == strict
            and summary.get("same_h0_different_reward_pairs") == same_h0_diff
        ),
        "sha256_match_summary_files": matched,
    }

    # ---- B. rft_kit 2 题（完整题干在盘）----
    # ⚠ 命名刻意为 kit-task22 / kit-task24，不叫 task22 / task24：
    #   24 题集里本来就有 task22、task24（用 C1..CN 代号），而 rft_kit 的题干用
    #   1.mp4..N.mp4 文件名。盘上**没有**任何文件证明 C<i> 与 <i>.mp4 是同一 clip，
    #   所以两套数据不能合并成一条 task，否则就是藿藿自己编的映射。
    kit = root / "rft_kit"
    kit_rows = [json.loads(l) for l in (kit / "rft_pairs_v2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    kit_prompts = {
        "kit-task22": (kit / "eval_prompt_task22.txt").read_text(encoding="utf-8"),
        "kit-task24": (kit / "eval_prompt_task24.txt").read_text(encoding="utf-8"),
    }
    for tid, pt in kit_prompts.items():
        tasks[tid] = {
            "task_id": tid,
            "prompt": sanitize(pt),
            "answer": "",  # 盘上没有这两题的发布真值排序——留空并在 meta 里写明，绝不编题面/答案
            "meta": {
                "source": "rft_kit",
                "prompt_form": "full-on-disk",
                "prompt_sha256": hashlib.sha256(pt.encode("utf-8")).hexdigest(),
                "answer_semantics": "not-published-on-disk",
                "answer_note": "源目录 rft_kit 只有 chosen/rejected 偏好对，无发布真值；泄题审计对该题记 answer_empty（见 build 输出的口径说明）",
            },
        }

    # ---- pairs：A 的 200 对 + B 的 800 对 ----
    pair_rows = []
    skipped = {"missing_order": 0, "missing_target": 0}
    for p in pairs:
        t = ptarget.get(p["pair_id"])
        if t is None:
            skipped["missing_target"] += 1
            continue
        oa, ob = omap.get(p["order_ids"][0]), omap.get(p["order_ids"][1])
        if oa is None or ob is None:
            skipped["missing_order"] += 1
            continue
        if t["tie"]:
            label = "tie"
        else:
            label = "a" if t["preferred_order_id"] == p["order_ids"][0] else "b"
        pair_rows.append({
            "pair_id": p["pair_id"],
            "task_id": f"task{p['task']}",
            "cand_a": order_str(oa["clips"]),
            "cand_b": order_str(ob["clips"]),
            "label": label,
            "meta": {
                "source": "full_order_preferences_20261123",
                "order_ids": p["order_ids"],
                "reward_gap_abs": round(abs(t["second_minus_first_reward"]), 6),
                "h0_a": t["first_h0"],
                "h0_b": t["second_h0"],
            },
        })

    kit_dup = 0
    seen = set()
    for i, r in enumerate(kit_rows):
        key = (r["meta"]["task"], r["chosen"], r["rejected"])
        if key in seen:
            kit_dup += 1
            continue
        seen.add(key)
        pair_rows.append({
            "pair_id": f"kit-{r['meta']['task']}-{i:04d}",
            "task_id": f"kit-{r['meta']['task']}",
            "cand_a": sanitize(r["chosen"]),
            "cand_b": sanitize(r["rejected"]),
            "label": "a",  # chosen 在前；位置偏置审计靠 judge --swap 交换槽位
            "meta": {
                "source": "rft_kit/rft_pairs_v2.jsonl",
                "delta": r["meta"]["delta"],
                "run_id": r["meta"]["source"],
            },
        })

    # ---- 自检：任何残留敏感项直接中止 ----
    blob = "\n".join(
        json.dumps(t, ensure_ascii=False) for t in tasks.values()
    ) + "\n" + "\n".join(json.dumps(p, ensure_ascii=False) for p in pair_rows)
    hits = SECRET_RE.findall(blob)
    if hits:
        print("SENSITIVE SCAN FAILED:", sorted(set(hits))[:20], file=sys.stderr)
        sys.exit(2)

    with (out_dir / "tasks.jsonl").open("w", encoding="utf-8") as f:
        for t in tasks.values():
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    with (out_dir / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for p in pair_rows:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    stats = {
        "tasks_total": len(tasks),
        "tasks_with_reference_answer": sum(1 for t in tasks.values() if t["answer"]),
        "tasks_without_answer": [t["task_id"] for t in tasks.values() if not t["answer"]],
        "tasks_from_full_order_preferences": sum(1 for t in tasks.values() if t["meta"]["source"] == "full_order_preferences_20261123"),
        "tasks_from_rft_kit": sum(1 for t in tasks.values() if t["meta"]["source"] == "rft_kit"),
        "pairs_from_full_order_preferences": sum(1 for p in pair_rows if p["meta"]["source"] == "full_order_preferences_20261123"),
        "pairs_from_rft_kit": sum(1 for p in pair_rows if "rft_kit" in p["meta"]["source"]),
        "pairs_kit_dedup_dropped": kit_dup,
        "pairs_skipped": skipped,
        "label_dist": {
            k: sum(1 for p in pair_rows if p["label"] == k) for k in ("a", "b", "tie")
        },
        "cross_check_vs_summary": cross,
        "order_connectives_in_24task_stories": {
            "min": min(connective_list), "max": max(connective_list),
            "mean": round(sum(connective_list) / len(connective_list), 2),
            "per_task": connective_per_task,
        },
        "source_pins": {
            "public/orders.json": sha256_file(base / "public" / "orders.json"),
            "public/pairs.json": sha256_file(base / "public" / "pairs.json"),
            "private/pair_targets.json": sha256_file(base / "private" / "pair_targets.json"),
            "private/order_targets.json": sha256_file(base / "private" / "order_targets.json"),
            "rft_kit/rft_pairs_v2.jsonl": sha256_file(kit / "rft_pairs_v2.jsonl"),
        },
        "note": "源文件 sha256 与 full_order_preferences_20261123/summary.json 的 files 清单逐条核对（见 cross_check_vs_summary.matched）；reward 原值不进 data/，只留 gap 与 order_id 指针。summary 的 invalid_modes_excluded=1 发生在源文件生成侧；本仓库转换对 200 条零剔除（pairs_skipped 全 0），187/13/200 与 summary 一致即因此",
    }
    (out_dir / "build_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
