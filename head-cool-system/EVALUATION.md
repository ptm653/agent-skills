# 頭冷やせシステム v1.0 自己適用・検証記録

検証日: 2026-10-24

## 目的

「頭冷やせシステム」を指示文として書いただけで終わらせず、**このスキル自身**をD0→D1→D2→D3→D4で評価した。5つの固有の図は `verification/diagrams.md`、構造化記録は `verification/self-application.json` を参照。

## D0 問題

- 観測: ユーザーはD0〜D4・再診断・実証を要求した。正規のスキル仕様は `SKILL.md` と補助ファイルで構成できる。
- 未確認: 別エージェントへインストール後の実運用効果。
- 問題の本体: 手順だけでは、目標すり替えや証拠なしの成功宣言を見落とす。

## D1 凍結した成功条件

最終検査を実行する**前**に、`verification/goal-lock-before-final-validation.json` にAC1〜AC6を設定し、Goal Lockを記録した。同ファイルにはD4未検証 (`unknown` / `incomplete`) が残されている。後から検査の基準を変更しないため、`goal_lock.sha256` は両記録で同じ値である。

| AC | 判定対象 |
|---|---|
| AC1 | Agent Skills形式 |
| AC2 | D0〜D4 / 2回 / 3系統 / 目標固定 |
| AC3 | 正例を通し反例を拒否 |
| AC4 | 回帰テスト全件合格 |
| AC5 | ZIP内包物と展開 |
| AC6 | 導入案内と限界を明記 |

## D2 仕組みの比較

- 指示だけ: 軽量だが失敗ログの矛盾を自動発見できない。
- トレースだけ: 追跡できるが、目標変更と合否判定の整合を人が毎回見る必要がある。
- **トレース＋監査＋反例テスト**: 記録上の典型的な自己矛盾をプログラムが拒否できる。ただし虚偽の証拠やUIの見栄えを機械で判定したわけではない。

## D3 実行と修正

1. スキルの5段階プロトコルと例を作成。
2. `scripts/audit.py` のGoal Lockチェック・AC完全性・証拠対応・失敗カウンターを作成。
3. 初期の自己検査で、**失敗した試行しかないのにD4の総合PASSを主張できる**という監査の穴を特定。
4. 「最後の失敗より後に成功試行がない場合は総合PASSを拒否」のチェックを追加し、回帰テストを追加。
5. さらに「同一方法2回」は連続した2試行だけでなく、別方法を挟んだ累積2回でも検出するよう改善。
6. 固定後の検査を実行。正常例・反例・YAML・ZIPの結果をファイルに保存。

## D4 目標との比較結果

| AC | 実測 | 判定 |
|---|---|---|
| AC1 | `verification/preflight.log`: YAML形式・名前一致・文字数制限を確認 | PASS |
| AC2 | `SKILL.md`に全段階・失敗切替条件・UNKNOWN規則を記載。テストでも存在確認 | PASS |
| AC3 | 正常例: 監査PASS。不正例: 目標変更・2回失敗・成功偽装の**3件**を検出して終了コード1 | PASS |
| AC4 | `verification/test-results.log`: **22件のunittest全件合格** | PASS |
| AC5 | ZIP事前生成、展開可能性・CRC・`SKILL.md`格納確認（最終ZIPも生成後に同様の検査を実行） | PASS |
| AC6 | READMEに導入と未インストールを明記 | PASS |

**今回確認できた結論:** 配布ファイルがAgent Skills形式として妥当であること、監査ルールに関する22件の回帰テストが通ること、意図的な反例を不合格にすることは確認した。

**今回まだ確認できていないこと:** 実際にCodex・ChatGPT Work・他モデルが本スキルを採用した場合の遵守率、実ゲーム/3D制作の主観品質向上、AIが実物の真偽を確かめたかどうか。ここは実運用で追加評価が必要。**「22テストが通った」=「AIが必ず冷静になる」ではない。**

## 検証の再実行

```bash
python scripts/audit.py check verification/goal-lock-before-final-validation.json
python scripts/audit.py check verification/self-application.json
python scripts/audit.py check assets/sample-trace.json
python scripts/audit.py check verification/negative-trace.json  # 仕様上、終了コード1が正しい
python -m unittest discover -s tests -v
```

`audit.py`は標準ライブラリだけで実行できる。フロントマター検査ではこの環境のPyYAMLを利用したが、スキル自体の利用には依存しない。
