#!/usr/bin/env bash
# 테스트 묶음을 동시에 실행하고, 하나라도 실패하면 1로 끝난다.
cd "$(dirname "$0")" || exit 1
set -o pipefail
pids=()
for c in Holidays Recurrence Search Reminders Shifts Storage Excel Ical Quick Autostart Release; do
  timeout 100 py -3.14 -m unittest "test_logic.$c" 2>&1 | sed "s/^/[$c] /" & pids+=($!)
done
rc=0
for p in "${pids[@]}"; do wait "$p" || rc=1; done
exit $rc
