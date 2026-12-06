#!/usr/bin/env python3
"""tests/test_evaluator.py — unittest（纯标准库，无 pytest）

覆盖：
  detect_leak（含「答案带空格、题干带空格」这一实测坑、空答案保护）
  rule_judge / rubric_format / rubric_adjacency
  judge --swap 与 stability 的闭环、一致率两个口径
  compare 缺字段必须明确报错（不再 KeyError / 不再静默 0）
  stability 缺 --swapped 必须报错（不再产出空报告）
  三个真实数字的复现（用仓库内脱敏副本 data/audits/，clone 后也能跑）
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import evaluator as ev  # noqa: E402

# 临时文件写在仓库内的自建 scratch 目录（本机沙箱不允许写系统 %TEMP%，
# 也不允许写 tempfile.mkdtemp 建的目录，只允许普通 makedirs 建的目录）。
SCRATCH = REPO / "tests" / "_scratch"
_seq = itertools.count(1)


@contextlib.contextmanager
def tmpdir():
    SCRATCH.mkdir(exist_ok=True)
    d = SCRATCH / f"c{next(_seq)}-{os.getpid()}"
    d.mkdir(exist_ok=True)
    try:
        yield str(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def write_jsonl_tmp(path: Path, rows) -> None:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


class TestDetectLeak(unittest.TestCase):
    def test_spaced_answer_and_prompt_counts_as_leak(self):
        """计划文档骨架的实测坑：两侧空白处理不同尺度时，完全泄题会被算成 0.33。

        答案 "C1 C2 C3" -> 去空格 "C1C2C3"；题干保留空格则最长公共子串只剩 "C1"。
        修正为两侧同尺度归一化后应为 1.0。
        """
        t = ev.Task("t1", "Clips in order: C1 C2 C3. Arrange them.", "C1 C2 C3", {})
        r = ev.detect_leak(t, 0.5)
        self.assertEqual(r["coverage"], 1.0)
        self.assertTrue(r["leaked"])
        # 旧口径同时输出，差异可见而不是被悄悄换掉
        self.assertLess(r["coverage_naive"], 1.0)

    def test_keyword_only_is_not_leak(self):
        t = ev.Task("t2", "Some clips mention C7 only.", "1 2 3 4 5 6 7 8", {})
        r = ev.detect_leak(t, 0.5)
        self.assertFalse(r["leaked"])
        self.assertLess(r["coverage"], 0.5)

    def test_empty_answer_guard(self):
        """空 answer 不能当分母（本仓库 kit-* 题就是无发布真值）。"""
        t = ev.Task("t3", "whatever prompt", "", {})
        r = ev.detect_leak(t, 0.5)
        self.assertEqual(r["coverage"], 0.0)
        self.assertFalse(r["leaked"])
        self.assertTrue(r["answer_empty"])

    def test_empty_prompt_guard(self):
        t = ev.Task("t4", "", "1 2 3", {})
        self.assertFalse(ev.detect_leak(t)["leaked"])


class TestRuleJudge(unittest.TestCase):
    def test_format_rubric_prefers_valid_permutation(self):
        hit = ev.rubric_format
        self.assertGreater(hit("ORDER: 1 2 3 4"), hit("ORDER: 1 1 2 2"))
        self.assertEqual(ev.rule_judge("ORDER: 1 2 3", "ORDER: 3 1 2", hit), "tie")

    def test_tie_when_equal(self):
        self.assertEqual(ev.rule_judge("a", "b", lambda s: 1.0), "tie")

    def test_adjacency_rubric_discriminates(self):
        ref = "1 2 3 4 5"
        hit = ev.rubric_adjacency(ref)
        self.assertEqual(hit("1 2 3 4 5"), 4.0)
        self.assertEqual(hit("5 4 3 2 1"), 0.0)
        self.assertEqual(ev.rule_judge("1 2 3 4 5", "5 4 3 2 1", hit), "a")

    def test_adjacency_empty_reference(self):
        self.assertEqual(ev.rubric_adjacency("")("1 2 3"), 0.0)

    def test_llm_judge_is_placeholder_with_clear_signature(self):
        judge = ev.build_llm_judge("some-model")
        with self.assertRaises(NotImplementedError):
            judge(ev.Pair("p", "t", "a", "b", None))


class TestStability(unittest.TestCase):
    def test_two_calibers(self):
        """同标签 != 同实际排序：两个口径必须分开算。"""
        rows = [
            {"pair_id": "p1", "winner": "a"},   # 交换后仍指着 a 槽位 -> 实际排序变成 b：标签一致、排序不一致
            {"pair_id": "p2", "winner": "a"},   # 交换后改指 b 槽位 -> 实际仍是 a：标签不一致、排序一致
            {"pair_id": "p3", "winner": "b"},   # 同 p1 的镜像
            {"pair_id": "p4", "winner": "tie"},
        ]
        flip = [
            {"pair_id": "p1", "winner": "a"},
            {"pair_id": "p2", "winner": "b"},
            {"pair_id": "p3", "winner": "b"},
            {"pair_id": "p4", "winner": "tie"},
        ]
        rep = ev._consistency(rows, flip)
        self.assertEqual(rep["pairs_compared"], 4)
        self.assertEqual(rep["same_label"], 3)
        self.assertEqual(rep["same_actual_order"], 2)
        self.assertEqual(rep["consistency_rate_actual"], 0.5)
        self.assertEqual(rep["consistency_rate_label"], 0.75)

    def test_missing_swapped_raises(self):
        """旧骨架 --swapped 可选、不传就静默产出 compared=0 的空报告 —— 必须报错。"""
        with tmpdir() as d:
            j = Path(d) / "j.jsonl"
            write_jsonl_tmp(j, [{"pair_id": "p1", "task_id": "t", "winner": "a"}])
            args = argparse_ns(judgements=str(j), swapped=None, source=None,
                               out=str(Path(d) / "o.json"), keep_detail=False)
            with self.assertRaises(SystemExit) as cm:
                ev.cmd_stability(args)
            self.assertIn("--swapped", str(cm.exception))

    def test_no_input_at_all_raises(self):
        args = argparse_ns(judgements=None, swapped=None, source=None, out="x.json", keep_detail=False)
        with self.assertRaises(SystemExit):
            ev.cmd_stability(args)

    def test_empty_intersection_refuses_empty_report(self):
        with tmpdir() as d:
            a = Path(d) / "a.jsonl"
            b = Path(d) / "b.jsonl"
            write_jsonl_tmp(a, [{"pair_id": "p1", "winner": "a"}])
            write_jsonl_tmp(b, [{"pair_id": "other", "winner": "a"}])
            args = argparse_ns(judgements=str(a), swapped=str(b), source=None,
                               out=str(Path(d) / "o.json"), keep_detail=False)
            with self.assertRaises(SystemExit) as cm:
                ev.cmd_stability(args)
            self.assertIn("compared=0", str(cm.exception))

    def test_judge_swap_feeds_stability(self):
        """闭环：judge --swap 产出的文件能直接被 stability 吃，且确定性规则通道
        在「实际排序」口径上必然 100% 一致（这是链路自检，不是模型结论）。"""
        with tmpdir() as d:
            pairs = Path(d) / "pairs.jsonl"
            tasks = Path(d) / "tasks.jsonl"
            write_jsonl_tmp(pairs, [
                {"pair_id": "p1", "task_id": "t1", "cand_a": "1 2 3 4", "cand_b": "4 3 2 1", "label": "a"},
                {"pair_id": "p2", "task_id": "t1", "cand_a": "1 2 3 4", "cand_b": "1 3 2 4", "label": "a"},
            ])
            write_jsonl_tmp(tasks, [{"task_id": "t1", "prompt": "x", "answer": "1 2 3 4", "meta": {}}])
            out = Path(d) / "j.jsonl"
            ev.main(["judge", "--pairs", str(pairs), "--tasks", str(tasks),
                     "--rubric", "adjacency", "--out", str(out), "--swap"])
            swapped = Path(d) / "j_swapped.jsonl"
            self.assertTrue(swapped.exists(), "judge --swap 必须自己产出 swapped 文件")
            rep = Path(d) / "s.json"
            ev.main(["stability", "--judgements", str(out), "--swapped", str(swapped), "--out", str(rep)])
            data = json.loads(rep.read_text(encoding="utf-8"))
            self.assertEqual(data["pairs_compared"], 2)
            self.assertEqual(data["consistency_rate_actual"], 1.0)

    def test_interpretation_field_pipeline_only(self):
        """pipeline 报告必须含 interpretation（1.0000 是链路自检不是发现）；
        source-replay 报告必须不含该字段（3/16 本身就是模型级结论）。"""
        with tmpdir() as d:
            pairs = Path(d) / "pairs.jsonl"
            tasks = Path(d) / "tasks.jsonl"
            write_jsonl_tmp(pairs, [
                {"pair_id": "p1", "task_id": "t1", "cand_a": "1 2 3 4", "cand_b": "4 3 2 1", "label": "a"},
            ])
            write_jsonl_tmp(tasks, [{"task_id": "t1", "prompt": "x", "answer": "1 2 3 4", "meta": {}}])
            j = Path(d) / "j.jsonl"
            ev.main(["judge", "--pairs", str(pairs), "--tasks", str(tasks),
                     "--rubric", "adjacency", "--out", str(j), "--swap"])
            rep = Path(d) / "s.json"
            ev.main(["stability", "--judgements", str(j),
                     "--swapped", str(Path(d) / "j_swapped.jsonl"), "--out", str(rep)])
            data = json.loads(rep.read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "pipeline")
            self.assertIn("interpretation", data)
            self.assertIn("wiring check only", data["interpretation"])

        src = REPO / "data" / "audits" / "boundary_label_swap_summary.json"
        if not src.exists():
            self.skipTest("data/audits/ 未生成（脱敏副本的生成规则见 docs/sanitization.md）")
        with tmpdir() as d:
            rep2 = Path(d) / "s2.json"
            ev.main(["stability", "--source", str(src), "--out", str(rep2)])
            data2 = json.loads(rep2.read_text(encoding="utf-8"))
            self.assertEqual(data2["mode"], "source-replay")
            self.assertNotIn("interpretation", data2)


class TestCompare(unittest.TestCase):
    def test_missing_score_field_raises_clearly(self):
        """旧骨架直接 base["score"] -> KeyError。现在必须给明确报错并列出可用键。"""
        with tmpdir() as d:
            b = Path(d) / "b.json"
            c = Path(d) / "c.json"
            b.write_text(json.dumps({"foo": 1}), encoding="utf-8")
            c.write_text(json.dumps({"score": 0.5}), encoding="utf-8")
            with self.assertRaises(SystemExit) as cm:
                ev.main(["compare", "--base", str(b), "--cand", str(c), "--out", str(Path(d) / "o.json")])
            msg = str(cm.exception)
            self.assertIn("没有可用的分数字段", msg)
            self.assertIn("foo", msg)

    def test_accepts_alternative_field_names(self):
        for key in ("score", "mean", "ordering", "reward"):
            with tmpdir() as d:
                b = Path(d) / "b.json"
                c = Path(d) / "c.json"
                b.write_text(json.dumps({key: 0.2}), encoding="utf-8")
                c.write_text(json.dumps({key: 0.1}), encoding="utf-8")
                out = Path(d) / "o.json"
                ev.main(["compare", "--base", str(b), "--cand", str(c), "--out", str(out)])
                rep = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(rep["baseline_field"], key)
                self.assertTrue(rep["delta"] < 0)
                self.assertIn("负结果", rep["verdict"])

    def test_nested_means_with_explicit_key(self):
        with tmpdir() as d:
            src = Path(d) / "sr.json"
            src.write_text(json.dumps({
                "groups": {"all": {"n": 8, "means": {"draft": 0.07924807638005182,
                                                     "proposal": 0.05003312452056871},
                                   "wins": 4, "ties": 0, "losses": 4}},
                "scope": "test",
            }), encoding="utf-8")
            out = Path(d) / "o.json"
            ev.main(["compare", "--source-report", str(src), "--base-key", "draft",
                     "--cand-key", "proposal", "--out", str(out)])
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(rep["n"], 8)
            self.assertEqual(rep["baseline_field"], "means.draft")
            self.assertEqual(rep["delta"], -0.029215)
            self.assertEqual(rep["wins_ties_losses"], [4, 0, 4])
            # n=8 是开发集口径，note 必须带「别和 24 题口径混用」
            self.assertIn("24 题", rep["note"])

    def test_wins_ties_losses_omitted_when_absent(self):
        """无 wins/ties/losses 数据时整个键省略，不再输出 [null, null, null]。"""
        with tmpdir() as d:
            b = Path(d) / "b.json"
            c = Path(d) / "c.json"
            b.write_text(json.dumps({"score": 0.2, "n": 24}), encoding="utf-8")
            c.write_text(json.dumps({"score": 0.1, "n": 24}), encoding="utf-8")
            out = Path(d) / "o.json"
            ev.main(["compare", "--base", str(b), "--cand", str(c), "--out", str(out)])
            rep = json.loads(out.read_text(encoding="utf-8"))
            self.assertNotIn("wins_ties_losses", rep)

    def test_note_is_dynamic_by_n(self):
        """note 按 n 动态生成：n=24 不得出现「别和 24 题口径混用」（那是自相矛盾的旧硬编码）。"""
        def note_for(n: int) -> str:
            with tmpdir() as d:
                b = Path(d) / "b.json"
                c = Path(d) / "c.json"
                b.write_text(json.dumps({"score": 0.2, "n": n}), encoding="utf-8")
                c.write_text(json.dumps({"score": 0.1, "n": n}), encoding="utf-8")
                out = Path(d) / "o.json"
                ev.main(["compare", "--base", str(b), "--cand", str(c), "--out", str(out)])
                return json.loads(out.read_text(encoding="utf-8"))["note"]
        self.assertNotIn("别和 24 题口径混用", note_for(24))
        self.assertIn("别和 24 题口径混用", note_for(8))
        n12 = note_for(12)
        self.assertNotIn("别和 24 题口径混用", n12)
        self.assertIn("n 为「题数」", n12)

    def test_source_ref_path_is_posix(self):
        """_source_ref 的 rel 路径必须是 posix 分隔符（旧实现硬编码 \\，Linux/CI 出混合路径）。"""
        with tmpdir() as d:
            deep = Path(d) / "data" / "audits" / "x.json"
            deep.parent.mkdir(parents=True, exist_ok=True)
            deep.write_text("{}", encoding="utf-8")
            ref = ev._source_ref(str(deep))
            self.assertEqual(ref["path"], "data/audits/x.json")
            self.assertNotIn("\\", ref["path"])

    def test_bad_key_lists_available_keys(self):
        with tmpdir() as d:
            b = Path(d) / "b.json"
            b.write_text(json.dumps({"score": 0.2}), encoding="utf-8")
            c = Path(d) / "c.json"
            c.write_text(json.dumps({"score": 0.1}), encoding="utf-8")
            with self.assertRaises(SystemExit) as cm:
                ev.main(["compare", "--base", str(b), "--cand", str(c),
                         "--base-key", "nope", "--out", str(Path(d) / "o.json")])
            self.assertIn("找不到字段", str(cm.exception))


class TestRealNumbersReproducible(unittest.TestCase):
    """三个真实数字必须在 clone 之后也能一键复现（用仓库内脱敏副本）。"""

    def test_boundary_label_swap_3_of_16(self):
        src = REPO / "data" / "audits" / "boundary_label_swap_summary.json"
        if not src.exists():
            self.skipTest("data/audits/ 未生成（脱敏副本的生成规则见 docs/sanitization.md）")
        with tmpdir() as d:
            out = Path(d) / "s.json"
            ev.main(["stability", "--source", str(src), "--out", str(out)])
            rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rep["pairs_compared"], 16)
        self.assertEqual(rep["same_actual_order"], 3)
        self.assertEqual(rep["same_label"], 13)
        self.assertEqual(rep["consistency_rate_actual"], 0.1875)
        self.assertTrue(rep["reproduces_declared"])

    def test_draft_vs_proposal_8_dev_tasks(self):
        src = REPO / "data" / "audits" / "multimodal_draft_candidate_session_report.json"
        if not src.exists():
            self.skipTest("data/audits/ 未生成（脱敏副本的生成规则见 docs/sanitization.md）")
        with tmpdir() as d:
            out = Path(d) / "c.json"
            ev.main(["compare", "--source-report", str(src), "--group", "all",
                     "--base-key", "draft", "--cand-key", "proposal", "--out", str(out)])
            rep = json.loads(out.read_text(encoding="utf-8"))
            # 原值（session_report.json:9-10）：draft 0.07924807…, proposal 0.05003312…
            self.assertAlmostEqual(rep["baseline"], 0.07924807638005182, places=12)
            self.assertAlmostEqual(rep["candidate"], 0.05003312452056871, places=12)
            self.assertEqual(rep["n"], 8, "这是 8 道开发题等权均分，不是 24 题")


class TestBuild(unittest.TestCase):
    def test_missing_task_field_raises(self):
        with tmpdir() as d:
            t = Path(d) / "t.jsonl"
            write_jsonl_tmp(t, [{"task_id": "t1", "prompt": "x"}])  # 缺 answer
            with self.assertRaises(SystemExit) as cm:
                ev.main(["build", "--tasks", str(t), "--out", str(Path(d) / "o.jsonl")])
            self.assertIn("缺字段", str(cm.exception))


def argparse_ns(**kw):
    import argparse
    return argparse.Namespace(**kw)


if __name__ == "__main__":
    unittest.main(verbosity=2)

