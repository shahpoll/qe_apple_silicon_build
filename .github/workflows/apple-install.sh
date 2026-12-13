#!/usr/bin/env bash
# Shared by opt-in native Mac jobs. All package and calculation
# paths belong to this job, including the source cache and the mock user home.
set -euo pipefail
mode=${1:?Expected hosted or device}
[[ "$mode" == hosted || "$mode" == device ]] || exit 2
work="${RUNNER_TEMP:?}/qe-${QE_CI_TOKEN:?}"
evidence="$work/evidence"
mkdir "$work"
mkdir "$evidence" "$work/home"
QE_PYTHON=$("${QE_PYTHON:-python3}" -I -B -c 'import sys; print(sys.executable)')
export QE_PYTHON
export HOME="$work/home" PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export QE_CACHE_DIR="$work/cache" QE_RUNS_DIR="$work/runs"
unset QE_BIN_PATH QE_PW_BIN PYTHONPATH

{
  echo "commit=$GITHUB_SHA mode=$mode architecture=$(uname -m)"
  sw_vers
  sysctl hw.logicalcpu hw.memsize
  "$QE_PYTHON" --version
  df -h "$work"
} | tee "$evidence/runner.log"
test "$(uname -m)" = arm64
if [[ "$mode" == device ]]; then
  if (( $(sysctl -n hw.logicalcpu) < 4 )); then
    echo 'Core qualification requires a prepared runner with at least four logical CPUs.' >&2
    exit 2
  fi
  "$QE_PYTHON" -B -m unittest discover -s tests -v 2>&1 | tee "$evidence/tooling-tests.log"
fi

package="$evidence/package"
"$QE_PYTHON" -B scripts/package_release.py --local-file --out-dir "$package"
# Exercise the shipped copy from outside the checkout. No release assets need
# to be published, and the installer cannot pick up packages from this repo.
cd "$work"
manifest=$("$QE_PYTHON" -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).as_uri())' "$package/manager.json")
bash "$package/install.sh" --local-file --manifest-url "$manifest" \
  --manager-prefix "$work/manager" --bin-dir "$work/bin" 2>&1 | tee "$evidence/bootstrap.log"
manager="$work/bin/qe-apple-silicon-build"
"$manager" doctor --deep --work-dir "$work" 2>&1 | tee "$evidence/doctor.log"

# Populate a new cache from the pinned upstream archive and external commits.
"$manager" install --fetch-only --cache-dir "$QE_CACHE_DIR" --download-timeout 600 \
  --out-dir "$evidence/fetch" 2>&1 | tee "$evidence/fetch.log"
"$manager" status "$evidence/fetch" | tee "$evidence/fetch-status.json"
"$manager" install --offline --cache-dir "$QE_CACHE_DIR" --profile core --jobs 2 \
  --build-timeout 4500 --install-prefix "$work/suite" \
  --out-dir "$evidence/build" 2>&1 | tee "$evidence/build.log"
"$manager" status "$evidence/build" | tee "$evidence/build-status.json"

suite=$("$QE_PYTHON" - "$evidence/build" "$work/suite" <<'PY'
import json
from pathlib import Path
import sys

run, prefix = map(Path, sys.argv[1:])
receipt = json.loads((run / 'install-result.json').read_text())
release = Path(receipt['candidate']).resolve()
if (receipt['state'] != 'PASS' or receipt['activation'] != 'INACTIVE'
        or release.parent != (prefix / 'releases').resolve()
        or (prefix / 'current').is_symlink() or (prefix / 'current').exists()):
    raise SystemExit('Expected a fresh, inactive QE installation inside runner storage')
print(release / 'bin')
PY
)
"$manager" smoke --qe-bin "$suite" --ranks 2 --out-dir "$evidence/smoke" \
  2>&1 | tee "$evidence/smoke.log"
"$manager" status "$evidence/smoke" | tee "$evidence/smoke-status.json"

# A hosted runner can have only three cores. It performs a two-rank smoke
# test. Reserve the full core campaign for an explicitly prepared device.
if [[ "$mode" == device ]]; then
  "$manager" check --qe-bin "$suite" --profile core --rank-sweep 1,2,4 \
    --pipeline-ranks 2 --repeat-count 3 --out-dir "$evidence/check" \
    2>&1 | tee "$evidence/check.log"
  "$manager" status "$evidence/check" | tee "$evidence/check-status.json"
  scope='Core qualification with 1, 2 and 4 MPI ranks'
else
  scope='Clean inactive build and two-rank smoke only'
fi
printf '### %s\n\nmacOS %s (%s), commit %s\n' "$scope" "$(sw_vers -productVersion)" \
  "$(uname -m)" "$GITHUB_SHA" >> "$GITHUB_STEP_SUMMARY"
