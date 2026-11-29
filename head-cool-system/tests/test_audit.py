"""Functional regression tests. Run: python -m unittest discover -s tests -v"""
import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "audit.py"
SPEC = importlib.util.spec_from_file_location("head_cool_audit", SCRIPT)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def sample():
    return json.loads((ROOT / "assets" / "sample-trace.json").read_text(encoding="utf-8"))


def fail_trial(id, method, family):
    return {"id": id, "method": method, "family": family, "outcome": "fail", "evidence": f"仮想試行ログ#{id}: ACに改善なし"}


def trial(id, method, family, outcome):
    return {"id": id, "method": method, "family": family, "outcome": outcome, "evidence": f"仮想試行ログ#{id}: {outcome}"}


def failed_trace(*attempts):
    t = sample()
    t["attempts"] = list(attempts)
    t["d4"]["results"][0] = {"acceptance_id": "AC1", "status": "fail", "evidence": "演習: 未達"}
    t["d4"]["verdict"] = "fail"
    return t


def pivot(id, trigger, new_family):
    return {"trigger_attempt_id": id, "trigger": trigger, "diagnosis": "原因を再診断", "d0_or_d2_revision": "因果構造を見直す", "new_family": new_family}


def re_lock(trace):
    trace["goal_lock"]["sha256"] = mod.goal_sha256(trace["goal_lock"])
    return trace


class HeadCoolSystemTests(unittest.TestCase):
    def assertHasCode(self, trace, code):
        issues = mod.audit(trace)
        self.assertTrue(any(x.startswith(code + ":") for x in issues), f"{code} not found in {issues}")

    def test_valid_example(self):
        self.assertEqual(mod.audit(sample()), [])

    def test_goal_change_after_lock_rejected(self):
        t = sample()
        t["goal_lock"]["goal"] = "達成困難なので見た目だけにする"
        self.assertHasCode(t, "LOCK")

    def test_success_criterion_change_rejected(self):
        t = sample()
        t["goal_lock"]["acceptance"][0]["criterion"] = "ボタンが押せればよい"
        self.assertHasCode(t, "LOCK")

    def test_missing_result_rejected(self):
        t = sample()
        t["d4"]["results"].pop()
        self.assertHasCode(t, "D4")

    def test_duplicate_ac_rejected(self):
        t = sample()
        t["goal_lock"]["acceptance"][1]["id"] = "AC1"
        re_lock(t)
        self.assertHasCode(t, "AC")

    def test_pass_without_evidence_rejected(self):
        t = sample()
        t["d4"]["results"][0]["evidence"] = ""
        self.assertHasCode(t, "EVIDENCE")

    def test_unknown_without_reason_rejected(self):
        t = sample()
        t["d4"]["results"][0] = {"acceptance_id": "AC1", "status": "unknown"}
        t["d4"]["verdict"] = "incomplete"
        self.assertHasCode(t, "UNKNOWN")

    def test_passing_verdict_with_unknown_rejected(self):
        t = sample()
        t["d4"]["results"][0] = {"acceptance_id": "AC1", "status": "unknown", "reason": "未確認"}
        self.assertHasCode(t, "VERDICT")

    def test_missing_observation_source_rejected(self):
        t = sample()
        t["d0"]["observations"][0]["source"] = ""
        self.assertHasCode(t, "D0")

    def test_same_diagram_rejected_in_full(self):
        t = sample()
        t["d1"]["diagram"] = t["d0"]["diagram"]
        self.assertHasCode(t, "DIAGRAM")

    def test_operation_without_ac_rejected(self):
        t = sample()
        t["d3"]["operations"][0]["acceptance_ids"] = ["AC500"]
        self.assertHasCode(t, "D3")

    def test_two_identical_failures_require_diagnosis(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "color-only", "color"), fail_trial("T2", "color-only", "color")]
        self.assertHasCode(t, "REPEAT")

    def test_interleaved_same_method_failures_still_need_diagnosis(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "color-only", "color"), fail_trial("T2", "resize", "size"), fail_trial("T3", "color-only", "color")]
        self.assertHasCode(t, "REPEAT")

    def test_renamed_methods_in_same_family_count_together(self):
        t = failed_trace(fail_trial("T1", "red-to-blue", "color"), fail_trial("T2", "resize", "size"), fail_trial("T3", "blue-to-green", "color"))
        self.assertHasCode(t, "REPEAT")
        t["pivots"] = [pivot("T3", "same_method_twice", "layout")]
        self.assertEqual(mod.audit(t), [])

    def test_renaming_method_cannot_bypass_family_stop(self):
        t = failed_trace(fail_trial("T1", "red", "color"), fail_trial("T2", "blue", "color"), fail_trial("T3", "green", "color"))
        t["pivots"] = [pivot("T2", "same_method_twice", "layout")]
        self.assertHasCode(t, "REPEAT")

    def test_same_method_cannot_be_relabelled_as_another_family(self):
        t = failed_trace(fail_trial("T1", "color-only", "color"), fail_trial("T2", "color-only", "new-color"))
        self.assertHasCode(t, "ATTEMPTS")

    def test_other_family_pass_does_not_reset_counter(self):
        t = failed_trace(fail_trial("T1", "red", "color"), trial("T2", "resize", "size", "pass"), fail_trial("T3", "blue", "color"))
        self.assertHasCode(t, "REPEAT")

    def test_same_family_pass_before_limit_resets_counter(self):
        t = failed_trace(fail_trial("T1", "red", "color"), trial("T2", "blue", "color", "pass"), fail_trial("T3", "red", "color"))
        self.assertEqual(mod.audit(t), [])

    def test_blocked_trial_neither_counts_nor_resets(self):
        t = failed_trace(fail_trial("T1", "red", "color"), trial("T2", "blue", "color", "blocked"))
        self.assertEqual(mod.audit(t), [])
        t["attempts"].append(fail_trial("T3", "green", "color"))
        self.assertHasCode(t, "REPEAT")

    def test_three_distinct_families_count_history_even_with_pass(self):
        t = failed_trace(fail_trial("T1", "red", "color"), trial("T2", "blue", "color", "pass"), fail_trial("T3", "big", "size"), fail_trial("T4", "center", "layout"))
        self.assertHasCode(t, "STRUCTURE")

    def test_two_failures_with_diagnosis_pass(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "color-only", "color"), fail_trial("T2", "color-only", "color"),
                         {"id": "T3", "method": "nearby-number", "family": "spatial-feedback", "outcome": "pass", "evidence": "仮想仕様検査で局所表示が確認できた"}]
        t["pivots"] = [{"trigger_attempt_id": "T2", "trigger": "same_method_twice", "diagnosis": "色では情報構造が直らない", "d0_or_d2_revision": "操作→フィードバック経路を見直す", "new_family": "spatial-feedback"}]
        self.assertEqual(mod.audit(t), [])

    def test_repeating_after_two_failures_rejected_even_with_pivot(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "color-only", "color"), fail_trial("T2", "color-only", "color"), fail_trial("T3", "color-only", "color")]
        t["pivots"] = [{"trigger_attempt_id": "T2", "trigger": "same_method_twice", "diagnosis": "色では解決しない", "d0_or_d2_revision": "配置構造に着目", "new_family": "layout"}]
        self.assertHasCode(t, "REPEAT")

    def test_claiming_pass_after_only_failed_attempts_rejected(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "color-only", "color")]
        self.assertHasCode(t, "VERDICT")

    def test_three_distinct_failures_require_structure_change(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout")]
        self.assertHasCode(t, "STRUCTURE")

    def test_three_distinct_with_structural_pivot_passes(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout"),
                         {"id": "T4", "method": "rewrite-flow", "family": "flow-redesign", "outcome": "pass", "evidence": "演習の構造変更が仕様に反映された"}]
        t["pivots"] = [{"trigger_attempt_id": "T3", "trigger": "three_families", "diagnosis": "色・サイズ・位置では操作の因果が伝わらない", "d0_or_d2_revision": "情報の表示タイミングを再設計", "new_family": "flow-redesign"}]
        self.assertEqual(mod.audit(t), [])

    def test_three_failures_with_old_family_pivot_rejected(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout")]
        t["pivots"] = [{"trigger_attempt_id": "T3", "trigger": "three_families", "diagnosis": "原因確認", "d0_or_d2_revision": "構造再検討", "new_family": "color"}]
        self.assertHasCode(t, "STRUCTURE")

    def test_three_failures_then_same_family_attempt_rejected(self):
        t = sample()
        t["attempts"] = [fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout"), fail_trial("T4", "yellow", "color")]
        t["pivots"] = [{"trigger_attempt_id": "T3", "trigger": "three_families", "diagnosis": "原因確認", "d0_or_d2_revision": "構造再検討", "new_family": "flow-redesign"}]
        self.assertHasCode(t, "STRUCTURE")

    def test_three_failures_then_unannounced_family_rejected(self):
        t = failed_trace(fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout"), fail_trial("T4", "rewrite-timing", "timing"))
        t["pivots"] = [pivot("T3", "three_families", "flow-redesign")]
        self.assertHasCode(t, "STRUCTURE")

    def test_structural_pivot_checks_first_executed_trial_not_blocked(self):
        t = failed_trace(fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout"), trial("T4", "try-audio", "audio", "blocked"), fail_trial("T5", "rewrite-flow", "flow-redesign"))
        t["pivots"] = [pivot("T3", "three_families", "flow-redesign")]
        self.assertEqual(mod.audit(t), [])
        t["attempts"][-1]["family"] = "timing"
        self.assertHasCode(t, "STRUCTURE")

    def test_conflicting_structural_pivots_rejected(self):
        t = failed_trace(fail_trial("T1", "red", "color"), fail_trial("T2", "big", "size"), fail_trial("T3", "center", "layout"))
        t["pivots"] = [pivot("T3", "three_families", "flow-redesign"), pivot("T3", "three_families", "timing")]
        self.assertHasCode(t, "STRUCTURE")

    def test_lock_command_refuses_overwrite(self):
        t = sample()
        t["goal_lock"]["goal"] = "勝手に変更"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trace.json"
            p.write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(mod.main(["lock", str(p)]), 2)
            check = json.loads(p.read_text(encoding="utf-8"))
            self.assertNotEqual(check["goal_lock"]["sha256"], mod.goal_sha256(check["goal_lock"]))

    def test_skill_header_and_sections_present(self):
        s = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(s.startswith("---\n"))
        self.assertIn("name: head-cool-system", s.split("---", 2)[1])
        self.assertIn("description:", s.split("---", 2)[1])
        self.assertLessEqual(len(s.splitlines()), 500)
        for stage in ("D0", "D1", "D2", "D3", "D4", "Goal Lock", "2回", "3系統", "UNKNOWN"):
            with self.subTest(stage=stage):
                self.assertIn(stage, s)


if __name__ == "__main__":
    unittest.main()
