#!/usr/bin/env bash
# Poll the public ticker for a whole matchday. Scheduled runs are often late or skipped, so one run
# keeps going. The live file is a single replaced commit on its own branch and never rebuilds the site.
set -uo pipefail
data=match-squads.json
limit=${WATCH_SECONDS:-19800}
published=''

publish() {
  local blob tree commit
  blob=$(git hash-object -w "$data") || return 1
  [ "$blob" = "$published" ] && return 0
  tree=$(printf '100644 blob %s\t%s\n' "$blob" "$data" | git mktree) || return 1
  commit=$(git commit-tree "$tree" -m 'Live matchday squads') || return 1
  git push -q --force origin "$commit:refs/heads/live-data" && published=$blob
}

while [ "$SECONDS" -lt "$limit" ]; do
  phase=$(python scripts/update_match_squads.py --check) || exit 1
  case $phase in
    live) python scripts/update_match_squads.py && publish || echo '::warning::Ticker derzeit nicht abrufbar, letzter Stand bleibt'
          sleep "${WATCH_PAUSE:-45}" ;;
    wait) sleep "${WATCH_PAUSE:-300}" ;;
    *) break ;;
  esac
done
