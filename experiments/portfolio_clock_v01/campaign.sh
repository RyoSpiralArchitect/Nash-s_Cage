#!/usr/bin/env bash
# Run from isolated, hash-checked source root with the registration at seal.json.
set -euo pipefail
test "$(uname -s)" = Linux
test "$(hostname -s)" = spiralreality
test ! -e completed
test ! -e returned-run
test "$(df -Pk . | awk 'END{print $4}')" -gt 2097152
export CUDA_VISIBLE_DEVICES='' PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
mkdir completed
trap 'printf "failed at line %d\n" "$LINENO" > completed/failure.txt' ERR
lane=experiments/portfolio_clock_v01
artifact=artifacts/portfolio_clock_v01/source_20261201
# All stages serial, CPU #0 verified in allowed affinity; <=6 files of potentially
# substantial size (panel & summary, <=128 MiB each; logs and receipts bounded).
taskset -c 0 nice -n 19 prlimit --as=1073741824 --fsize=134217728 --cpu=600 -- timeout 600 python3 -m unittest discover -s "$lane" -p 'test_*.py' > completed/tests.log 2>&1
taskset -c 0 nice -n 19 prlimit --as=1073741824 --fsize=134217728 --cpu=600 -- timeout 600 python3 "$lane/run.py" run --seal seal.json --out returned-run > completed/run.log 2>&1
taskset -c 0 nice -n 19 prlimit --as=1073741824 --fsize=134217728 --cpu=600 -- timeout 600 python3 "$lane/audit.py" --cohort "$artifact/cohort.jsonl" --summary returned-run/summary.json --panel returned-run/panel.tsv.gz > completed/recount.json
test "$(du -sk returned-run completed | awk '{n+=$1}END{print n}')" -le 524288
sha256sum returned-run/{panel.tsv.gz,summary.json,receipt.json} completed/{tests.log,run.log,recount.json} seal.json > completed/SHA256SUMS
