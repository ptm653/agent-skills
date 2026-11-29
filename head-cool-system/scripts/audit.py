#!/usr/bin/env python3
"""Head Cool System trace sanity checker. Python 3.9+; stdlib only.

This validates record consistency, not the truth of evidence or creative quality.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def goal_sha256(lock: dict[str, Any]) -> str:
    snapshot = {k: lock.get(k) for k in ("goal", "acceptance", "constraints")}
    canon = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def audit(trace: Any) -> list[str]:
    issues: list[str] = []

    def err(code: str, message: str) -> None:
        issues.append(f"{code}: {message}")

    if not isinstance(trace, dict):
        return ["TRACE: JSONの最上位はオブジェクトにしてください"]
    if not nonempty(trace.get("task")):
        err("TASK", "taskを記入してください")
    mode = trace.get("mode")
    if mode not in ("full", "light"):
        err("MODE", "modeはfullまたはlight")
        mode = "full"

    lock = trace.get("goal_lock")
    acceptance: list[Any] = []
    ac_ids: list[str] = []
    if not isinstance(lock, dict):
        err("GOAL", "goal_lockが必要です")
        lock = {}
    if not nonempty(lock.get("goal")):
        err("GOAL", "goal_lock.goalを明記してください")
    if not isinstance(lock.get("constraints"), list):
        err("GOAL", "constraintsは配列です。ない場合は[]")
    if isinstance(lock.get("acceptance"), list):
        acceptance = lock["acceptance"]
    if not acceptance:
        err("AC", "acceptanceに少なくとも1条件が必要")
    for i, item in enumerate(acceptance):
        if not isinstance(item, dict):
            err("AC", f"acceptance[{i}]はオブジェクトです")
            continue
        aid = item.get("id")
        if not isinstance(aid, str) or not re.fullmatch(r"AC[1-9][0-9]*", aid):
            err("AC", f"acceptance[{i}]のidはAC1などの形式")
        else:
            ac_ids.append(aid)
        for key in ("criterion", "verification"):
            if not nonempty(item.get(key)):
                err("AC", f"acceptance[{i}].{key}が空です")
    if len(set(ac_ids)) != len(ac_ids):
        err("AC", "ACのidが重複しています")

    sha = lock.get("sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        err("LOCK", "goal_lock.sha256がありません。lockコマンドで固定してください")
    elif sha != goal_sha256(lock):
        err("LOCK", "D1の受け入れ条件・目的・制約がGoal Lock後に変更されています")

    d0 = trace.get("d0") if isinstance(trace.get("d0"), dict) else {}
    obs = d0.get("observations", [])
    if not isinstance(obs, list) or not obs:
        err("D0", "現状の観測を1つ以上記録してください")
    else:
        for i, item in enumerate(obs):
            if not isinstance(item, dict) or not nonempty(item.get("fact")) or not nonempty(item.get("source")):
                err("D0", f"observations[{i}]にはfactとsourceが必要")
    if not nonempty(d0.get("problem")):
        err("D0", "problemにユーザー視点の問題を記述してください")
    if not isinstance(d0.get("unknowns"), list):
        err("D0", "unknowns配列を作成（ない場合は[]）")

    d1 = trace.get("d1") if isinstance(trace.get("d1"), dict) else {}
    d2 = trace.get("d2") if isinstance(trace.get("d2"), dict) else {}
    d3 = trace.get("d3") if isinstance(trace.get("d3"), dict) else {}
    d4 = trace.get("d4") if isinstance(trace.get("d4"), dict) else {}
    diagrams = []
    for stage, content in (("d0", d0), ("d1", d1), ("d2", d2), ("d3", d3), ("d4", d4)):
        drawing = content.get("diagram")
        if mode == "full" and not nonempty(drawing):
            err("DIAGRAM", f"{stage}には案件固有の図が必要です")
        if nonempty(drawing):
            diagrams.append(drawing.strip())
    if mode == "full" and len(diagrams) != len(set(diagrams)):
        err("DIAGRAM", "全フェーズで同じ図を使い回さないでください")

    for key in ("hypothesis", "discriminating_test"):
        if not nonempty(d2.get(key)):
            err("D2", f"{key}に因果仮説と識別テストを記述してください")
    alts = d2.get("alternatives")
    if not isinstance(alts, list) or not alts:
        err("D2", "少なくとも1つの手法系統を記録してください")
    elif mode == "full" and len({a.get("family") for a in alts if isinstance(a, dict) and nonempty(a.get("family"))}) < 2:
        err("D2", "fullでは少なくとも2系統の代替手法を比較してください")
    if isinstance(alts, list):
        for i, alt in enumerate(alts):
            if not isinstance(alt, dict) or not nonempty(alt.get("family")) or not nonempty(alt.get("tradeoff")):
                err("D2", f"alternatives[{i}]にはfamilyとtradeoffが必要です")

    ops = d3.get("operations")
    if not isinstance(ops, list) or not ops:
        err("D3", "operationsに実際の操作、またはブロッカー確認を記録してください")
    else:
        for i, op in enumerate(ops):
            if not isinstance(op, dict):
                err("D3", f"operations[{i}]が不正です")
                continue
            for key in ("action", "expected_effect"):
                if not nonempty(op.get(key)):
                    err("D3", f"operations[{i}].{key}が空です")
            links = op.get("acceptance_ids")
            if not isinstance(links, list) or not links:
                err("D3", f"operations[{i}]に対応ACがありません")
            elif any(x not in ac_ids for x in links):
                err("D3", f"operations[{i}]に存在しないACがあります")

    attempts = trace.get("attempts", [])
    pivots = trace.get("pivots", [])
    if not isinstance(attempts, list):
        err("ATTEMPTS", "attemptsは配列です")
        attempts = []
    if not isinstance(pivots, list):
        err("PIVOT", "pivotsは配列です")
        pivots = []
    valid_pivots = [p for p in pivots if isinstance(p, dict)]
    seen_attempt_ids: set[str] = set()
    method_families: dict[str, str] = {}
    failed_families: set[str] = set()
    repeated_triggers: set[str] = set()
    failed_family_counts: dict[str, int] = {}
    banned_families: set[str] = set()
    first_three_families: set[str] = set()
    must_change_structure_after: str | None = None
    first_structural_attempt: tuple[str, str] | None = None
    for i, at in enumerate(attempts):
        if not isinstance(at, dict):
            err("ATTEMPTS", f"attempts[{i}]はオブジェクトです")
            continue
        aid, method, family, outcome, evidence = (at.get(k) for k in ("id", "method", "family", "outcome", "evidence"))
        if not all(nonempty(v) for v in (aid, method, family, evidence)) or outcome not in ("pass", "fail", "blocked"):
            err("ATTEMPTS", f"attempts[{i}]にid/method/family/outcome/evidenceが必要")
            continue
        if aid in seen_attempt_ids:
            err("ATTEMPTS", f"重複id: {aid}")
        seen_attempt_ids.add(aid)
        method, family = method.strip(), family.strip()
        previous_family = method_families.setdefault(method, family)
        if family != previous_family:
            err("ATTEMPTS", f"{aid}: 同じ手法{method}の系統を{previous_family}から{family}へ変更しています")
        # blocked は未実行・検証不能。失敗にも成功にも数えない。
        if outcome == "blocked":
            continue
        if family in banned_families:
            err("REPEAT", f"{aid}: 同一系統{family}を2回失敗後も続けています")
        if must_change_structure_after is not None:
            if first_structural_attempt is None:
                first_structural_attempt = (aid, family)
            if family in first_three_families:
                err("STRUCTURE", f"{aid}: 3系統失敗後、構造転換前の手法系統{family}で続行しています")
        if outcome == "fail":
            failed_family_counts[family] = failed_family_counts.get(family, 0) + 1
            failed_families.add(family)
            if failed_family_counts[family] == 2:
                repeated_triggers.add(aid)
                banned_families.add(family)
            if len(failed_families) >= 3 and must_change_structure_after is None:
                first_three_families = set(failed_families)
                must_change_structure_after = aid
        elif outcome == "pass":
            failed_family_counts[family] = 0
    for pivot in valid_pivots:
        pid = pivot.get("trigger_attempt_id")
        reason = pivot.get("trigger")
        if not nonempty(pid) or pid not in seen_attempt_ids:
            err("PIVOT", f"未登録試行を参照しています: {pid}")
        if reason not in ("same_method_twice", "three_families", "other"):
            err("PIVOT", f"不明なtrigger: {reason}")
        if not nonempty(pivot.get("diagnosis")) or not nonempty(pivot.get("d0_or_d2_revision")):
            err("PIVOT", "原因診断とD0/D2の見直しを明記してください")
        if reason == "three_families" and not nonempty(pivot.get("new_family")):
            err("PIVOT", "3系統失敗後には新しい構造的手法を記録してください")
    for trigger_id in repeated_triggers:
        if not any(p.get("trigger_attempt_id") == trigger_id and p.get("trigger") == "same_method_twice" for p in valid_pivots):
            err("REPEAT", f"{trigger_id}: 同一系統2回失敗後の原因再診断がありません")
    if must_change_structure_after is not None:
        trigger_id = must_change_structure_after
        matching = [p for p in valid_pivots if p.get("trigger_attempt_id") == trigger_id and p.get("trigger") == "three_families"]
        if not matching:
            err("STRUCTURE", f"{trigger_id}: 3系統失敗後の構造見直しがありません")
        elif len(matching) != 1:
            err("STRUCTURE", f"{trigger_id}: 構造転換の記録は1件に確定してください")
        elif nonempty(matching[0].get("new_family")):
            new_family = matching[0]["new_family"].strip()
            if new_family in first_three_families:
                err("STRUCTURE", f"{trigger_id}: 失敗済み3系統に戻っています")
            if first_structural_attempt is not None:
                aid, family = first_structural_attempt
                if family != new_family:
                    err("STRUCTURE", f"{aid}: 構造転換で申告した系統{new_family}と実際の試行系統{family}が一致しません")

    results = d4.get("results")
    result_ids: list[str] = []
    states: list[str] = []
    if not isinstance(results, list):
        err("D4", "results配列が必要です")
        results = []
    for i, result in enumerate(results):
        if not isinstance(result, dict):
            err("D4", f"results[{i}]が不正です")
            continue
        rid, status = result.get("acceptance_id"), result.get("status")
        if rid not in ac_ids:
            err("D4", f"results[{i}]のACがGoal Lockにありません")
        else:
            result_ids.append(rid)
        if status not in ("pass", "fail", "unknown"):
            err("D4", f"results[{i}]のstatusが不正です")
        else:
            states.append(status)
        if status in ("pass", "fail") and not nonempty(result.get("evidence")):
            err("EVIDENCE", f"{rid}: {status}に証拠がありません")
        if status == "unknown" and not nonempty(result.get("reason")):
            err("UNKNOWN", f"{rid}: 未検証の理由がありません")
    if sorted(result_ids) != sorted(ac_ids):
        err("D4", "D1の全ACを重複なく検証してください")
    verdict = d4.get("verdict")
    expected = "fail" if "fail" in states else "incomplete" if "unknown" in states or not states else "pass"
    if verdict != expected:
        err("VERDICT", f"総合結果は{expected}であるべきですが{verdict}です")
    # Do not accept a success claim if the chronological log ends with an
    # unresolved failed trial. This catches a common self-justifying trace.
    if verdict == "pass" and attempts:
        last_fail = max((i for i, at in enumerate(attempts) if isinstance(at, dict) and at.get("outcome") == "fail"), default=-1)
        last_pass = max((i for i, at in enumerate(attempts) if isinstance(at, dict) and at.get("outcome") == "pass"), default=-1)
        if last_pass <= last_fail:
            err("VERDICT", "最終の失敗より後に成功試行がないのに総合PASSを主張しています")
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="頭冷やせシステム 記録監査（実物の真偽を保証しません）")
    parser.add_argument("command", choices=("lock", "check"))
    parser.add_argument("trace", help="UTF-8 JSONファイル")
    args = parser.parse_args(argv)
    path = Path(args.trace)
    try:
        trace = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ERROR: JSONを読めません: {exc}", file=sys.stderr)
        return 2
    if args.command == "lock":
        if not isinstance(trace, dict) or not isinstance(trace.get("goal_lock"), dict):
            print("ERROR: goal_lockがありません", file=sys.stderr)
            return 2
        lock = trace["goal_lock"]
        digest = goal_sha256(lock)
        old = lock.get("sha256")
        if old and old != digest:
            print("ERROR: 既存Goal Lockと異なります。元の記録を保持し、正式な目標変更を新しいtraceに記録してください", file=sys.stderr)
            return 2
        lock["sha256"] = digest
        path.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"LOCKED {digest}")
        return 0
    problems = audit(trace)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print(f"RESULT: FAIL ({len(problems)}件の記録上の問題)")
        return 1
    print("RESULT: PASS (記録の整合性のみ。実物の品質・証拠の真正性は未検証)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
