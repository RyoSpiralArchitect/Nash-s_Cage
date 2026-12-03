# NC-DEADLINE-RETRY-01 | Deadline contact, displacement and recording

**One question.** Before a common deadline, does giving the last two calls to unsuccessful first contacts increase the number of different households actually reached? A call not made to a still-waiting household is the opportunity cost. The unit here is *first personal contact by the deadline*, not an attempt, a recorded contact, an installation, a prevented injury or a life saved. Eight households, equal durations, independent latent types, stage-specific observation probabilities and service limits are model inputs, not municipal estimates.

**実測から模擬検査へ。** [現地の公表記録](../2026-12-04-heat-evidence/)は、後続支援が実際にあったことと、その記録法が経路によって違いうることを示す。未連絡世帯に同じ枠で初めて電話した場合の応答は記されていない。そこで同じ期限と同じ世帯の潜在応答を両方策に与え、期限内に誰と話せたかと、そのうち何件が記録に残るかを別々に数える。[事前の問い・判定基準](DESIGN.ja.md)、[機械可読の条件](plan.json)、[結果と具体例](RESULTS.ja.md)。

**判定。** 主条件（8枠）では、前半の初回がつながりやすい順と、その逆順で、再試行優先による実到達の期待差はそれぞれ +0.458、−0.492世帯。後者で初回の成功だけが3分の1しか記録されないとすれば、**同じ記録法を両方策に適用しても**、成功記録の差は +0.492件となる。均一な場合は実到達の期待差ゼロだが、世帯の型の確率で重み付けすると「両方策で人数は同じなのに到達先が違う」割合は311/1024。33条件は選んだ条件の数で、現実の発生確率ではない。成功した追加電話だけを根拠に一律の予約を支持できないが、逆に常に初回優先を勧められるわけでもない。詳しい数値は[全条件の分数表](run/cells.csv)。

**再現。** このディレクトリで `python3 verify.py`（Python 3.10以上、標準ライブラリのみ、ネットワーク不要）。[検証用入口](verify.py)は一時ディレクトリで[主計算](run.py)と[別実装の全数再計算](audit/independent.py)を実行し、当時の分数表・[独立照合](audit/verified.json)と比較する。保存された計画や結果を上書きしない。異なる世帯型は各条件6,561通り、33条件の比較値は各27項目。詳しい照合範囲は[監査ノート](audit/README.ja.md)。

**来歴。** [内容固定のローカル記録](freeze.json)には計画・主実装・固定用コードの当時のSHA-256と時計時刻、[主実行の記録](run/receipt.json)にはその固定記録および出力表のハッシュ、開始・終了時刻がある。ここに収めたのは当時の凍結入力・実行結果・独立検算であり、原資料の数値の改訂ではない。別実装は数え方を照合したもので、独立したフィールド観測・外部監査ではない。**後から論文のリポジトリに取り込んだことは、実行前に公開登録されたことの証拠にはならない。** 時刻はローカル記録で、第三者による証明や、結果前のGit祖先コミットの主張はしない。
