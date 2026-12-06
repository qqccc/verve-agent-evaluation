#!/usr/bin/env python3
"""evaluator.py — 四阶段最小可运行评测骨架（纯标准库）

四阶段（对应 docs/evaluation-protocol.md 里冻结的流程）：
    build      构建/审计评测集，标记泄题与不可区分样本
    judge      成对比较评审，输出逐对判定；--swap 同时产出交换版
    stability  交换一致性审计，得到位置偏置基线；--source 直接吃真实审计产物
    compare    基线 vs 候选 的效果对照（允许并如实记录负结果）

设计约束：
    * 只用标准库。`pip install -r requirements.txt` 是空操作，装不装都能跑。
    * 评审器可插拔：`rule_judge` 是可跑的确定性实现；`build_llm_judge` 只留签名。
    * 阶段之间只传产物、不传状态，任意一段可单独重跑。
    * 报告里每个数字都带 `sources` 字段，写明它来自盘上哪个文件（根路径以
      `<LOCAL_VERVE_ROOT>` 代号出现，不落真实用户目录）。

用法（与 README 的快速开始一致，可直接复制粘贴）：
    python evaluator.py build     --tasks data/tasks.jsonl --out reports/tasks_audited.jsonl
    python evaluator.py judge     --pairs data/pairs.jsonl --out reports/judgements.jsonl --swap
    python evaluator.py stability --judgements reports/judgements.jsonl \
                                  --swapped reports/judgements_swapped.jsonl --out reports/stability.json
    python evaluator.py compare   --base reports/base.json --cand reports/cand.json --out reports/compare.json

真实数据复现（不需要自己造输入，脱敏副本已入库 data/audits/，规则见 docs/sanitization.md）：
    python evaluator.py stability --source <...>/boundary_label_swap_20261123/summary.json \
                                  --out reports/stability_boundary_label_swap.json
    python evaluator.py compare   --source-report <...>/multimodal_draft_candidate_20261123/session_report.json \
                                  --base-key draft --cand-key proposal --out reports/compare_draft_vs_proposal.json
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Iterable, Iterator

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("evaluator")

# ---------------------------------------------------------------- 数据结构


@dataclass
class Task:
    task_id: str
    prompt: str
    answer: str            # 真值/参照答案；泄题检测就是拿它和题干比
    meta: dict = field(default_factory=dict)


@dataclass
class Pair:
    pair_id: str
    task_id: str
    cand_a: str
    cand_b: str
    label: str | None = None   # "a" / "b" / None（无金标，只用于稳定性审计）


@dataclass
class Judgement:
    pair_id: str
    task_id: str
    winner: str            # "a" / "b" / "tie" —— 位置口径（A/B 槽位）
    judge: str             # 评审器名称，便于两类评审对照
    raw: dict = field(default_factory=dict)


# ---------------------------------------------------------------- IO


def read_jsonl(path: str) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_jsonl(path: str, rows: Iterable[dict]) -> int:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
    log.info("wrote %d rows -> %s", n, path)
    return n


def write_json(path: str, obj: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    log.info("wrote -> %s", path)


def read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 阶段 1：构建与泄题审计

_WS = re.compile(r"\s+")


def _squash(text: str) -> str:
    """去掉所有空白。泄题比对两侧都要做，见 detect_leak 的说明。"""
    return _WS.sub("", text or "")


def detect_leak(task: Task, threshold: float = 0.5) -> dict:
    """判定题干是否按原文顺序泄露答案。

    做法：求「答案」与「题干」的最长公共子串，其占答案长度的比例即泄露覆盖率。
    覆盖率 >= threshold 视为泄题——题干线性包含答案顺序时该值接近 1.0，
    只是提到关键词时很低，比关键词命中更贴合实际问题。

    ⚠ 对计划文档骨架的一处修正（实测出来的，不是猜的）：
      骨架只对 answer 去空格（`"".join(task.answer.split())`），prompt 保留空格。
      于是答案 "C1 C2 C3" -> "C1C2C3"，而题干里写的是 "C1 C2 C3"，
      最长公共子串只剩 "C1"（2/6 = 0.33），本该是 1.0 的完全泄题被判成没泄。
      真实评测集里答案和题干几乎都是带分隔符的 token 序列，所以这个偏差是系统性的。
      这里改成**两侧同尺度归一化**（都去空白），并同时输出旧口径的 coverage_naive，
      让两种算法的差异在报告里可见，而不是悄悄换个数。
    """
    ans = _squash(task.answer)
    prompt = task.prompt
    sq_prompt = _squash(prompt)
    if not ans or not sq_prompt:
        # 空答案（本仓库里 kit-* 题就是这种：真值排序未发布）直接判不泄题，
        # 不能让 len(ans) 当分母。
        return {
            "coverage": 0.0,
            "coverage_naive": 0.0,
            "fragment": "",
            "leaked": False,
            "answer_empty": not bool(ans),
        }

    m = difflib.SequenceMatcher(None, ans, sq_prompt, autojunk=False).find_longest_match(
        0, len(ans), 0, len(sq_prompt)
    )
    coverage = m.size / len(ans)

    # 旧口径（只去答案侧空白），仅作对照输出
    mn = difflib.SequenceMatcher(None, ans, prompt, autojunk=False).find_longest_match(
        0, len(ans), 0, len(prompt)
    )
    coverage_naive = mn.size / len(ans)

    return {
        "coverage": round(coverage, 4),
        "coverage_naive": round(coverage_naive, 4),
        "fragment": sq_prompt[m.b:m.b + m.size][:80],
        "leaked": coverage >= threshold,
        "answer_empty": False,
    }


def detect_indistinguishable(task: Task) -> dict:
    """不可区分性审计：题干是否根本没给出可用的排序依据。

    与 summary.json 里 same_h0_different_reward_pairs 是两回事——那个是
    「同一 H0 先验命中数、但真值 reward 不同」，属于打分器口径；
    这里只看题干文本本身的信息量。两个数都在 README 里出现，各标各的出处。
    """
    meta = task.meta or {}
    form = str(meta.get("prompt_form", ""))
    return {
        "prompt_is_pointer": form in ("pointer", "summary-reconstruction"),
        "gold_order_published": bool(meta.get("answer_semantics", "").startswith("reference")),
    }


def cmd_build(args) -> None:
    rows = []
    leak_cnt = 0
    empty_ans = 0
    for d in read_jsonl(args.tasks):
        missing = [k for k in ("task_id", "prompt", "answer") if k not in d]
        if missing:
            raise SystemExit(f"build: {d.get('task_id', '?')} 缺字段 {missing}（tasks.jsonl 每行需 task_id/prompt/answer/meta）")
        task = Task(d["task_id"], d["prompt"], d["answer"], d.get("meta", {}))
        audit = detect_leak(task, args.leak_threshold)
        audit.update(detect_indistinguishable(task))
        if audit["leaked"]:
            leak_cnt += 1
        if audit["answer_empty"]:
            empty_ans += 1
        rows.append({**asdict(task), **audit})
    n = write_jsonl(args.out, rows)
    log.info(
        "泄题样本 %d / %d（阈值 %.2f）；无真值答案 %d 条（见 meta.answer_semantics）",
        leak_cnt, n, args.leak_threshold, empty_ans,
    )


# ---------------------------------------------------------------- 阶段 2：成对比较评审


def _tokens(s: str) -> list[str]:
    """把候选答案拆成 token 序列（兼容 "C6 C7" 与 "ORDER: 2 8 5 ..."）。"""
    body = re.sub(r"^.*ORDER:\s*", "", (s or "").strip(), flags=re.I)
    return [t for t in _WS.split(body) if t]


def rubric_format(text: str) -> float:
    """可跑的规则评审实现（v0）：只看格式合规与排列合法性，不看内容。

    这是刻意的：规则通道不该偷看任何参照信息。它能判的东西有限，
    大量样本会落到 tie —— 而 tie 率本身就是「规则通道够不够用」的度量，
    这正是两类评审对照要的东西。
    """
    toks = _tokens(text)
    if not toks:
        return 0.0
    numeric = all(re.fullmatch(r"\d+", t) for t in toks)
    unique = len(set(toks)) == len(toks)
    score = 0.0
    if unique:
        score += 0.5
    if numeric:
        score += 0.5
    if numeric and unique:
        # 完整排列（1..n 各出现一次）再加一分
        nums = sorted(int(t) for t in toks)
        if nums == list(range(1, len(toks) + 1)):
            score += 1.0
    return score


def rubric_keyword(text: str) -> float:
    """计划文档骨架里的关键词命中版，保留为可选通道（对 ORDER 串基本恒为 0）。"""
    return float(sum(w in (text or "") for w in ("完整", "准确", "结构")))


RUBRICS: dict[str, Callable[[str], float]] = {
    "format": rubric_format,
    "keyword": rubric_keyword,
}


def rubric_adjacency(reference: str) -> Callable[[str], float]:
    """确定性规则通道：候选与参照排序的「同向相邻对」命中数。

    这是官方打分器（complete-video reward 里的 adj 项）的最小可复现代理：
    不需要任何模型调用，纯函数，因此**没有位置偏置**——拿它跑 stability
    得到 100% 一致是预期结果，作用是验证链路本身没写错；
    真实的位置偏置水位（3/16）来自模型评审通道，用 `stability --source` 复现。

    reference 为空时退化为 0 分（该题无发布真值，见 data/tasks.jsonl 的 meta）。
    """
    ref = _tokens(reference)
    ref_pairs = set(zip(ref, ref[1:]))
    if not ref_pairs:
        return lambda s: 0.0

    def _hit(text: str) -> float:
        toks = _tokens(text)
        if not toks:
            return 0.0
        return float(sum(1 for pair in zip(toks, toks[1:]) if pair in ref_pairs))

    return _hit


def rule_judge(a: str, b: str, rubric_hit: Callable[[str], float], tie_eps: float = 1e-6) -> str:
    """规则评审：命中 rubric 得分高者胜，差值过小判 tie。"""
    sa, sb = rubric_hit(a), rubric_hit(b)
    if abs(sa - sb) < tie_eps:
        return "tie"
    return "a" if sa > sb else "b"


def build_llm_judge(model: str, rubric_prompt: str | None = None) -> Callable[[Pair], str]:
    """LLM-as-Judge 适配层：换成真实调用即可，签名保持不变。

    接真实评审器时只需实现三件事，返回值仍是 "a" / "b" / "tie"（位置口径）：
        1. 用 rubric_prompt + pair.cand_a/cand_b 构造评审输入（A/B 槽位要随机化，
           否则测不出位置偏置——见 stability 子命令）；
        2. 调 API 拿原始响应，塞进 Judgement.raw 以便复核；
        3. 解析成 'a' / 'b' / 'tie'；解析失败请抛异常，不要默认成 tie，
           否则一致率会被静默抬高。
    """
    def _judge(pair: "Pair") -> str:
        raise NotImplementedError(
            f"接 {model}：构造 rubric prompt -> 调 API -> 解析 'a'/'b'/'tie'"
        )
    return _judge


def _swap_out(out_path: str) -> str:
    p = Path(out_path)
    return str(p.with_name(p.stem + "_swapped" + p.suffix))


def cmd_judge(args) -> None:
    # adjacency 通道要用参照排序（即「打分器代理」），所以必须能查到 task 的 answer；
    # format / keyword 通道不看任何参照信息。
    answers: dict[str, str] = {}
    if args.rubric == "adjacency":
        if not args.tasks:
            raise SystemExit("judge: --rubric adjacency 需要 --tasks 提供参照排序（该通道是打分器代理，不是无参照评审）")
        for d in read_jsonl(args.tasks):
            answers[d["task_id"]] = d.get("answer", "")

    def hit_for(task_id: str) -> Callable[[str], float]:
        if args.rubric == "adjacency":
            return rubric_adjacency(answers.get(task_id, ""))
        return RUBRICS[args.rubric]

    rows = list(read_jsonl(args.pairs))
    out = []
    swapped = []
    for d in rows:
        missing = [k for k in ("pair_id", "task_id", "cand_a", "cand_b") if k not in d]
        if missing:
            raise SystemExit(f"judge: {d.get('pair_id', '?')} 缺字段 {missing}（pairs.jsonl 每行需 pair_id/task_id/cand_a/cand_b/label）")
        pair = Pair(d["pair_id"], d["task_id"], d["cand_a"], d["cand_b"], d.get("label"))
        rubric = hit_for(pair.task_id)
        winner = rule_judge(pair.cand_a, pair.cand_b, rubric)
        out.append({
            **asdict(Judgement(pair.pair_id, pair.task_id, winner, args.judge_name,
                               {"score_a": rubric(pair.cand_a), "score_b": rubric(pair.cand_b)})),
            "label": pair.label,
        })
        if args.swap:
            # 交换 A/B 槽位后重判：winner 是「交换后的槽位口径」，
            # winner_actual 把它映射回原始候选（a<->b），tie 不变。
            w2 = rule_judge(pair.cand_b, pair.cand_a, rubric)
            back = {"a": "b", "b": "a", "tie": "tie"}[w2]
            swapped.append({
                "pair_id": pair.pair_id,
                "task_id": pair.task_id,
                "winner": w2,
                "winner_actual": back,
                "judge": args.judge_name,
                "raw": {"score_a": rubric(pair.cand_b), "score_b": rubric(pair.cand_a)},
                "label": pair.label,
            })

    write_jsonl(args.out, out)
    if args.swap:
        sp = args.swap_out or _swap_out(args.out)
        write_jsonl(sp, swapped)
        log.info("--swap 已产出交换版 -> %s（stability 的输入由本命令自己闭环）", sp)
    ties = sum(1 for r in out if r["winner"] == "tie")
    log.info("rule 通道判定：tie %d / %d（tie 率即该通道的区分力缺口）", ties, len(out))
    labeled = [r for r in out if r["label"] in ("a", "b") and r["winner"] != "tie"]
    if labeled:
        agree = sum(1 for r in labeled if r["winner"] == r["label"])
        log.info("与金标一致 %d / %d（仅严格偏好对；tie 不计入分母）", agree, len(labeled))


# ---------------------------------------------------------------- 阶段 3：交换一致性基线

# 位置口径 vs 实际排序口径：boundary_label_swap 的真实数据里两个数不一样
# （same_actual_order=3, same_label=13，出处 rft_boundary_pilot/boundary_label_swap_20261123/summary.json:3-4）。
# 只报其中一个都会被问倒，所以两个都算、都写进报告。


def _consistency(rows: list[dict], flip: list[dict]) -> dict:
    by_id = {r["pair_id"]: r for r in flip}
    compared = kept_actual = kept_label = 0
    detail = []
    for r in rows:
        pid = r["pair_id"]
        if pid not in by_id:
            continue
        s = by_id[pid]
        compared += 1
        w1 = r["winner"]
        w2 = s["winner"]
        # 交换版若已带 winner_actual 就直接用；否则按 a<->b 映射回去
        w2_actual = s.get("winner_actual") or {"a": "b", "b": "a", "tie": "tie"}[w2]
        same_actual = (w1 == w2_actual)
        same_label = (w1 == w2)
        kept_actual += int(same_actual)
        kept_label += int(same_label)
        detail.append({
            "pair_id": pid, "original": w1, "swapped": w2,
            "swapped_actual": w2_actual, "same_actual_order": same_actual, "same_label": same_label,
        })
    return {
        "pairs_compared": compared,
        "same_actual_order": kept_actual,
        "same_label": kept_label,
        "consistency_rate_actual": round(kept_actual / compared, 4) if compared else None,
        "consistency_rate_label": round(kept_label / compared, 4) if compared else None,
        "detail": detail,
    }


def cmd_stability(args) -> None:
    """同一对样本交换 A/B 位置后重判，统计判定是否一致。
    一致率低 = 评审器位置偏置严重，该基线是后续所有结论的可信度上限。

    两种输入模式（互斥，必须给一种）：
      1) --judgements + --swapped：吃本仓库 judge 产出的两份 jsonl；
      2) --source：吃真实审计产物的 summary.json（含 units / same_actual_order / same_label / rows），
         直接复现盘上那个数字，不用重跑模型。
    """
    if bool(args.source) == bool(args.judgements or args.swapped):
        raise SystemExit(
            "stability: 必须二选一 —— (a) --judgements + --swapped 两份 jsonl，"
            "或 (b) --source 指向含 units/same_actual_order/rows 的 summary.json。"
            "（旧骨架里 --swapped 可选、不传就静默产出 compared=0 的空报告，这个坑已堵）"
        )

    if args.source:
        src = read_json(args.source)
        for k in ("units", "rows"):
            if k not in src:
                raise SystemExit(f"stability: --source {args.source} 里没有 {k} 字段，不是交换审计的 summary.json")
        rows = src["rows"]
        recomputed_actual = sum(1 for r in rows if r.get("same_actual_order"))
        recomputed_label = sum(1 for r in rows if r.get("same_label"))
        units = src["units"]
        if units != len(rows):
            raise SystemExit(f"stability: --source 声明 units={units} 但 rows 有 {len(rows)} 条，对不上")
        declared = src.get("same_actual_order")
        report = {
            "mode": "source-replay",
            "pairs_compared": units,
            "same_actual_order": recomputed_actual,
            "same_label": recomputed_label,
            "consistency_rate_actual": round(recomputed_actual / units, 4) if units else None,
            "consistency_rate_label": round(recomputed_label / units, 4) if units else None,
            "declared_in_source": {
                "units": src.get("units"),
                "same_actual_order": declared,
                "same_label": src.get("same_label"),
            },
            "reproduces_declared": (declared == recomputed_actual) if declared is not None else None,
            "note": (
                "两个口径都报：按「实际排序」算是 "
                f"{recomputed_actual}/{units}，按「标签」算是 {recomputed_label}/{units}。"
                "只说其中一个会被问倒——标签一致只说明模型稳定地指着同一个槽位字母，"
                "实际排序一致才说明它真的偏好同一个排序。"
            ),
            "sources": [_source_ref(args.source)],
            "detail": rows if args.keep_detail else [],
        }
        write_json(args.out, report)
        log.info(
            "复现：same_actual_order=%d/%d (%.4f)，same_label=%d/%d；源文件声明 %s -> 一致=%s",
            recomputed_actual, units, report["consistency_rate_actual"] or 0.0,
            recomputed_label, units, declared, report["reproduces_declared"],
        )
        return

    if not args.swapped:
        raise SystemExit("stability: 用了 --judgements 就必须给 --swapped（judge --swap 会自动产出）")
    rows = list(read_jsonl(args.judgements))
    flip = list(read_jsonl(args.swapped))
    rep = _consistency(rows, flip)
    if rep["pairs_compared"] == 0:
        raise SystemExit(
            "stability: 两份 jsonl 的 pair_id 交集为空（compared=0），拒绝产出空报告。"
            "检查 --swapped 是否由同一批 pairs 经 judge --swap 生成。"
        )
    rep["mode"] = "pipeline"
    rep["note"] = (
        "一致率即评审器位置偏置水位，低于阈值则单次判定不可作为证据。"
        "主指标看 consistency_rate_actual（同一实际排序）；"
        "consistency_rate_label 只说明指着同一个 A/B 字母。"
    )
    rep["interpretation"] = (
        "wiring check only: the deterministic rule channel is position-invariant "
        "by construction, so same_actual_order=1000/1000 is an identity, not a "
        "finding. Model-level position bias is the 3/16 number reproduced via --source."
    )
    rep["sources"] = [_source_ref(args.judgements), _source_ref(args.swapped)]
    if not args.keep_detail:
        rep["detail"] = rep["detail"][:50]
        rep["detail_truncated_to"] = 50
    write_json(args.out, rep)
    log.info(
        "compared=%d 实际排序一致=%d (%.4f) 标签一致=%d (%.4f)",
        rep["pairs_compared"], rep["same_actual_order"], rep["consistency_rate_actual"],
        rep["same_label"], rep["consistency_rate_label"],
    )


# ---------------------------------------------------------------- 阶段 4：效果对照（允许负结果）

# 兼容多种字段名：不同实验目录里同一个意思叫法不一样，直接 base["score"] 会 KeyError。
_SCORE_KEYS = ("score", "mean", "ordering", "reward", "mean_ordering", "mean_reward")


def _source_ref(path: str) -> dict:
    """出处：相对代号路径 + 文件 sha256，不写本机绝对路径。"""
    p = Path(path)
    try:
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        digest = None
    parts = p.parts
    rel = Path(*parts[-3:]).as_posix() if len(parts) >= 3 else p.name
    return {"path": rel, "name": p.name, "sha256": digest}


def resolve_score(obj, wanted: str | None = None, label: str = "base") -> tuple[str, float]:
    """从各种形状的产物里取一个标量分数，取不到就明确报错（不静默给 0）。"""
    if isinstance(obj, dict):
        if wanted:
            if wanted in obj and isinstance(obj[wanted], (int, float)):
                return wanted, float(obj[wanted])
            for nest in ("means", "metrics", "group", "all"):
                sub = obj.get(nest)
                if isinstance(sub, dict) and wanted in sub and isinstance(sub[wanted], (int, float)):
                    return f"{nest}.{wanted}", float(sub[wanted])
            raise SystemExit(
                f"compare: {label} 里找不到字段 {wanted!r}；可用键 = {sorted(obj.keys())}"
            )
        for k in _SCORE_KEYS:
            if k in obj and isinstance(obj[k], (int, float)):
                return k, float(obj[k])
            sub = obj.get("means")
            if isinstance(sub, dict) and k in sub and isinstance(sub[k], (int, float)):
                return f"means.{k}", float(sub[k])
        raise SystemExit(
            f"compare: {label} 里没有可用的分数字段（试过 {list(_SCORE_KEYS)} 与 means.*）；"
            f"可用键 = {sorted(obj.keys())}。显式传 --base-key/--cand-key 指定。"
        )
    raise SystemExit(f"compare: {label} 不是 JSON 对象（得到 {type(obj).__name__}）")


def cmd_compare(args) -> None:
    if bool(args.source_report) == bool(args.base and args.cand):
        raise SystemExit(
            "compare: 二选一 —— (a) --base + --cand 两份分数 json，"
            "或 (b) --source-report 指向含 groups.*.means 的真实 session_report.json"
        )

    if args.source_report:
        src = read_json(args.source_report)
        groups = src.get("groups")
        if not isinstance(groups, dict):
            raise SystemExit(f"compare: --source-report 里没有 groups 字段；可用键 = {sorted(src.keys())}")
        grp = groups.get(args.group)
        if not isinstance(grp, dict):
            raise SystemExit(f"compare: groups 里没有 {args.group!r}；可用组 = {sorted(groups)}")
        bk, bv = resolve_score(grp, args.base_key, "base")
        ck, cv = resolve_score(grp, args.cand_key, "cand")
        report = _compare_payload(bk, bv, ck, cv, grp, [args.source_report], args.source_report)
        write_json(args.out, report)
        log.info("delta=%+.6f -> %s", report["delta"], report["verdict"])
        return

    base = read_json(args.base)
    cand = read_json(args.cand)
    bk, bv = resolve_score(base, args.base_key, "base")
    ck, cv = resolve_score(cand, args.cand_key, "cand")
    report = _compare_payload(bk, bv, ck, cv, base, [args.base, args.cand], None)
    report["batches"] = {"base": base.get("n"), "cand": cand.get("n")}
    write_json(args.out, report)
    log.info("delta=%+.6f -> %s", report["delta"], report["verdict"])


def _compare_payload(bk: str, bv: float, ck: str, cv: float, grp: dict,
                     paths: list[str], source_report: str | None) -> dict:
    delta = cv - bv
    n = grp.get("n")
    report = {
        "baseline": bv,
        "candidate": cv,
        "baseline_field": bk,
        "candidate_field": ck,
        "delta": round(delta, 6),
        "verdict": "净收益" if delta > 0 else "无净收益（负结果，如实记录）",
        "n": n,
    }
    # 无数据时整个键省略，不再输出 [null, null, null] 这种假三元组
    wtl = [grp.get("wins"), grp.get("ties"), grp.get("losses")]
    if any(v is not None for v in wtl):
        report["wins_ties_losses"] = wtl
    # note 按 n 动态生成：24 题口径 / 8 题开发集口径 / 其他 n 给中性文案，
    # 不再对 n=24 的报告硬编码「别和 24 题口径混用」。
    if n == 24:
        note = "n 为「题数」而非样本条数：本行即 24 题等权均分口径（见 README 的口径说明）。"
    elif n == 8:
        note = (
            "n 为「题数」而非样本条数：这些均值是开发题等权均分，"
            "别和 24 题口径混用（见 README 的口径说明）。"
        )
    else:
        note = (
            "n 为「题数」而非样本条数：引用前先对照 README 的口径说明，"
            "确认该均值属于哪个题集。"
        )
    report["note"] = note
    report["sources"] = [_source_ref(p) for p in paths]
    # 源文件自带的 gain 字段可能用的是**另一对**均值（实测：multimodal_draft_candidate 的
    # gain = reviewed_raw − draft，而不是 proposal − draft）。差值口径不同就明写，
    # 别让人以为我们的 delta 和它对不上是算错了。
    if isinstance(grp.get("gain"), (int, float)) and abs(grp["gain"] - delta) > 1e-9:
        report["source_gain_field"] = {
            "value": grp["gain"],
            "note": "源文件的 gain 与本行 delta 取自不同的字段对，两者都真；引用时按各自口径",
        }
    if source_report:
        report["scope_from_source"] = read_json(source_report).get("scope")
    return report


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="四阶段评测骨架（纯标准库）")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="构建/审计评测集")
    b.add_argument("--tasks", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--leak-threshold", type=float, default=0.5,
                   help="答案被题干覆盖的比例超过该值即判泄题（默认 0.5）")
    b.set_defaults(fn=cmd_build)

    j = sub.add_parser("judge", help="成对比较评审")
    j.add_argument("--pairs", required=True)
    j.add_argument("--out", required=True)
    j.add_argument("--tasks", help="adjacency 通道需要：tasks.jsonl（提供参照排序）")
    j.add_argument("--rubric", choices=sorted(RUBRICS) + ["adjacency"], default="adjacency",
                   help="规则通道：adjacency=与参照排序的邻接命中（默认，需 --tasks）；"
                        "format=只看排列合法性；keyword=计划文档的关键词版")
    j.add_argument("--judge-name", default="rule-v0", help="写进 judgements 的评审器名")
    j.add_argument("--swap", action="store_true",
                   help="同时产出交换 A/B 槽位后的重判结果，供 stability 直接吃")
    j.add_argument("--swap-out", help="交换版输出路径（默认在 --out 名字后加 _swapped）")
    j.set_defaults(fn=cmd_judge)

    s = sub.add_parser("stability", help="交换一致性基线")
    s.add_argument("--judgements", help="judge 产出的原始判定 jsonl")
    s.add_argument("--swapped", help="judge --swap 产出的交换版 jsonl")
    s.add_argument("--source", help="真实交换审计 summary.json（units/same_actual_order/rows）")
    s.add_argument("--out", required=True)
    s.add_argument("--keep-detail", action="store_true", help="报告里保留逐条明细")
    s.set_defaults(fn=cmd_stability)

    c = sub.add_parser("compare", help="基线 vs 候选 效果对照")
    c.add_argument("--base", help="基线分数 json")
    c.add_argument("--cand", help="候选分数 json")
    c.add_argument("--source-report", help="真实 session_report.json（含 groups.*.means）")
    c.add_argument("--group", default="all", help="--source-report 时用哪个组（默认 all）")
    c.add_argument("--base-key", help="基线字段名，如 draft / mean / ordering")
    c.add_argument("--cand-key", help="候选字段名，如 proposal / mean / ordering")
    c.add_argument("--out", required=True)
    c.set_defaults(fn=cmd_compare)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
