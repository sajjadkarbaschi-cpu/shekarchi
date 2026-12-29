#!/usr/bin/env bash
set -euo pipefail

base=$(git rev-parse HEAD)
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add docs/deals.json docs/price-history.json

if ! git diff --cached --quiet; then
  git commit -m "Refresh deals snapshot"
fi

# Never force-push over a newer source revision.
git fetch --quiet origin main
remote=$(git rev-parse FETCH_HEAD)
local_head=$(git rev-parse HEAD)
if [ "$remote" != "$base" ] && [ "$remote" != "$local_head" ]; then
  echo "::notice::A newer main revision exists; skipping this publication."
  echo "publish=false" >> "$GITHUB_OUTPUT"
  exit 0
fi

if [ "$local_head" != "$remote" ]; then
  if ! git push origin HEAD:main; then
    git fetch --quiet origin main
    remote=$(git rev-parse FETCH_HEAD)
    if [ "$remote" != "$local_head" ]; then
      if [ "$remote" != "$base" ]; then
        echo "::notice::Main changed during push; skipping this publication."
        echo "publish=false" >> "$GITHUB_OUTPUT"
        exit 0
      fi
      echo "::error::Snapshot push failed; main has not changed."
      exit 1
    fi
  fi
fi
echo "publish=true" >> "$GITHUB_OUTPUT"
