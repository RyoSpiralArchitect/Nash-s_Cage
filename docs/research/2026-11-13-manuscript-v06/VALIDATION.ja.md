# v0.6 検証記録

検証日：2026-11-13 JST。対象は論文・資料・設計の改稿と、そのbuild契約。
新しい研究実験、Furnace投入、現実の政策効果推定は行っていない。

## 原稿とPDF

- 起点：`ab01671`。v0.1–v0.5と全凍結実験・旧24-profile設計への差分なし。
- TeX SHA-256：`1004dd6584b3a6e5531aae520e4a5cba4b5160152063bd37c9b23761f2ca649e`
- bibliography SHA-256：`04d9e393106a513236e10d7ba59afd3df3e2cbdc522715b43dd05c53c278d7a3`
- PDF SHA-256：`82968bd33145276bbd14400baff4278786478770cd6319bb74fccea2f094b467`
- PDFは42枚（表紙＋本文等41ページ）。Tectonic 0.17.0、BibTeX backend。
- 最終logにundefined reference/citation、missing character、overfull/underfull boxなし。
  inputenc無効化、shell escape無効化、BibTeX fallbackの非致命的な警告は残る。
  Tectonicにはフォント要求の診断出力もある。警告ゼロとは呼ばない。

LaTeX compile skillのコンパイラ指定で最初のbuildを確認し、最終版は同じTectonicで
`-X compile --keep-logs --keep-intermediates --outdir ... --untrusted` によりlogを保持して再buildした。
`make paper` のXeLaTeX経路そのものをこの環境で実行したとはしない。

## 検査の境界

`make verify` は212 testsと既存のsmoke・reference・feasibility・sustained・power accountingの検査に合格。
root閉包はv0.6の3ファイルを加え73 records。本文修正後の最終manifestも再検証した。
この回帰確認は、新しい実験案の実行・実証ではない。

waiting-contestability専用laneはroot `make verify` に含まれず、今回は再実行していない。
その入力・出力・receiptと本文に引き継いだ数値は変更していない。
独立したfork review、GitHub CI、新PR・push・mergeは今回行っていない。

## 紙面・静的整合性・clean export

最終PDFの42枚をrenderし、5枚のcontact sheetで全ページを確認。
希望・COP31・新設計の追加箇所は拡大表示でも確認した。
仮説の開始行と章見出しがページ末に残る箇所をNeedspaceで修正した。

- bibliography 71 keys、引用71 keys。重複key、未解決引用・相互参照、重複labelなし。
- 変更した9 Markdown文書のローカルリンク先に欠落なし（外部URLの全数可用性検査ではない）。
- 設計の直積算術：48 worlds、主解析クラス4 worlds、672 records。軌跡・結果は計算していない。
- v0.5から引き継いだdevelopment / executability twins / waiting twinsの結果節は、TeX本文の完全一致を確認。
- staged diffの空白検査に合格。

検証記録の本節追記前のstaged tree `a379d25cadaa0a6bc1815a772a14becafa9b0ea4` を
`git archive` で空の一時ディレクトリへ展開し、`make verify` とTectonic buildを再実行した。両方exit 0。
clean treeでも212 tests・73 recordsと、既存fixtureのreplayが通った。
このあと変更したのは本検証記録のみで、論文入力・PDF・build契約は同一である。

clean PDFと配布PDFは42/42ページで抽出テキストが一致した。
**PDFのバイト列は一致しない**ため、バイト再現とは呼ばない。
clean build PDF SHA-256：`34f7b764ee5c5a1c71d1aae9c3ebf4a631cafa127dcbcd867aa510cf0d3e09d5`。
同一Tectonic環境での再構築と紙面確認であり、別実装・別環境の検証や独立の真正性証明ではない。

テキスト抽出にはbundled pypdfを使用した。fontTools不在による一部CFFフォント解析の警告があり、
抽出テキストだけで数式字形の正しさを判定していない。置換文字・`??`は検出されず、紙面も併せて確認した。
pdftotextはこの環境では見つからず未使用。環境への追加インストールはしていない。

作業用log・render・検算スクリプトはRepo内 `.tmp/paper-v06/`、clean exportは
`/tmp/nash-v06-clean.WIKrmc/` に置いた無追跡資料であり、配布用の永続artifactとはしない。
