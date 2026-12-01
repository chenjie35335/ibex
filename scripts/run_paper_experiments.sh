#!/usr/bin/env bash
# One-command host entry point; execution is delegated to the Docker launcher.
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ "${IBEX_PAPER_IN_DOCKER:-0}" != 1 ]]; then
    exec bash "$ROOT/docker/paper/run.sh" "$@"
fi
CPUS="$(python3 -c 'import os; print(min(4, max(1, len(os.sched_getaffinity(0)) // 4)))')"
JOBS=1
OUTPUT="$ROOT/logs/paper"
PILOT=1
PILOT_ONLY=0
PLAN_ONLY=0

usage() {
    cat <<'HELP'
Usage: bash scripts/run_paper_experiments.sh [options]

Runs dependency checks, CoreMark build if missing, a bug-0 pilot, the full
three-repeat suite, aggregation, plots, and a case export. Uses the activated
Docker simulator/Spike environment. All paths are resolved from the repository.

  --cpus N         Total CPU affinity limit (default: quarter of available, max 4)
  --jobs N         Concurrent bug cases (default: 1; must be <= cpus)
  --output DIR     Full result directory (default: logs/paper)
  --pilot-only     Run only the bug-0 timing pilot and aggregate its results
  --skip-pilot     Skip the pilot; run the full suite
  --plan-only      Write full/pilot command plans without dependencies or simulation
  -h, --help       Show help

Example: bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2
Completed batches are reused. Incomplete repeat directories must be moved aside
before retrying. Do not change source files or resource options during a run.
HELP
}

while (($#)); do
    case "$1" in
        --cpus|--jobs|--output)
            if (($# < 2)) || [[ -z "$2" ]]; then
                echo "Missing value for $1" >&2
                exit 2
            fi
            case "$1" in
                --cpus) CPUS="$2" ;;
                --jobs) JOBS="$2" ;;
                --output) OUTPUT="$2" ;;
            esac
            shift 2 ;;
        --pilot-only) PILOT_ONLY=1; shift ;;
        --skip-pilot) PILOT=0; shift ;;
        --plan-only) PLAN_ONLY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done
if ((PILOT_ONLY && !PILOT)); then
    echo '--pilot-only and --skip-pilot cannot be combined' >&2
    exit 2
fi
python3 - "$CPUS" "$JOBS" <<'PY'
import os, sys
try:
    cpus, jobs = map(int, sys.argv[1:])
    assert 1 <= jobs <= cpus <= len(os.sched_getaffinity(0))
except (ValueError, AssertionError):
    sys.exit('Require 1 <= jobs <= cpus <= available CPUs')
PY
OUTPUT="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).expanduser().resolve())' "$OUTPUT")"
PILOT_OUTPUT="${OUTPUT}-pilot"
CASE_OUTPUT="${OUTPUT}-case"
PROJECT="$ROOT/tools/ibex_sbfl_batch"
BASE=(--cpus "$CPUS" --jobs "$JOBS")

# Planning is deliberately available without uv, simulator, or CoreMark.
if ((PLAN_ONLY)); then
    if ((PILOT)); then
        python3 scripts/paper_experiments.py plan "${BASE[@]}" \
            --case 0 --group timing --output "$PILOT_OUTPUT"
    fi
    if ((!PILOT_ONLY)); then
        python3 scripts/paper_experiments.py plan "${BASE[@]}" --output "$OUTPUT"
    fi
    exit 0
fi

LOG_ROOT="${OUTPUT}-driver"
mkdir -p "$LOG_ROOT"
DRIVER_LOG="$LOG_ROOT/$(date +%Y%m%d-%H%M%S)-$$.log"
exec > >(tee -a "$DRIVER_LOG") 2>&1
trap 'rc=$?; echo "[FAILED] line $LINENO, exit $rc. See driver log: $DRIVER_LOG"; exit "$rc"' ERR

printf '[START] repository=%s\n[RESOURCES] cpus=%s jobs=%s\n[LOG] %s\n' "$ROOT" "$CPUS" "$JOBS" "$DRIVER_LOG"
for tool in uv git make patch cargo verilator srec_cat; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "[ERROR] Missing $tool; activate/configure the server experiment environment first."
        exit 1
    fi
done
VERILATOR_ACTUAL="$(verilator --version | awk '{print $2}')"
if [[ "$VERILATOR_ACTUAL" != 5.038 ]]; then
    echo "[ERROR] Paper requires Verilator 5.038; found $VERILATOR_ACTUAL"
    exit 1
fi
verilator --version
pkg-config --exists riscv-riscv riscv-disasm riscv-fdt
cat /opt/paper-toolchain.txt

echo '[PREPARE] Python batch environment'
uv sync --project "$PROJECT" --frozen
PYTHON=(uv run --project "$PROJECT" --frozen python)
"${PYTHON[@]}" -c 'import sys; assert sys.version_info >= (3, 11), "Python >=3.11 required"'
uv run --project "$PROJECT" --frozen fusesoc --version
if ((!PILOT_ONLY)); then
    # Resolve plotting dependencies before spending time on the experiments.
    uv run --project "$PROJECT" --frozen --with matplotlib python -c 'import matplotlib; print("matplotlib", matplotlib.__version__)'
fi
"${PYTHON[@]}" -m unittest discover -s scripts -p 'test_paper*.py'

if [[ ! -s examples/sw/benchmarks/coremark/coremark.elf ]]; then
    echo '[PREPARE] Building CoreMark with one make job'
    command -v riscv32-unknown-elf-gcc >/dev/null
    make -C examples/sw/benchmarks/coremark -j1 SUPPRESS_PCOUNT_DUMP=1
fi
if [[ ! -s examples/sw/benchmarks/coremark/coremark.elf ]]; then
    echo '[ERROR] CoreMark build did not produce coremark.elf'
    exit 1
fi

if ((PILOT)); then
    echo '[PILOT] bug 0; ProFL and ProFL-FTCR; three repeats each'
    "${PYTHON[@]}" scripts/paper_experiments.py plan "${BASE[@]}" \
        --case 0 --group timing --output "$PILOT_OUTPUT"
    "${PYTHON[@]}" scripts/paper_experiments.py run "${BASE[@]}" \
        --case 0 --group timing --output "$PILOT_OUTPUT"
    "${PYTHON[@]}" scripts/paper_experiments.py aggregate --output "$PILOT_OUTPUT"
fi
if ((PILOT_ONLY)); then
    echo "[DONE] Pilot results: $PILOT_OUTPUT"
    exit 0
fi

echo '[FULL] 30 configurations × 3 repeats × 126 bugs'
"${PYTHON[@]}" scripts/paper_experiments.py plan "${BASE[@]}" --output "$OUTPUT"
"${PYTHON[@]}" scripts/paper_experiments.py run "${BASE[@]}" --output "$OUTPUT"
"${PYTHON[@]}" scripts/paper_experiments.py aggregate --output "$OUTPUT"

echo '[PLOT] Sensitivity curves and Top-k success distribution'
uv run --project "$PROJECT" --frozen --with matplotlib python \
    scripts/plot_paper_experiments.py --results "$OUTPUT"

echo '[CASE] Exporting a real localization with intermediate evidence'
if [[ -d "$CASE_OUTPUT" ]]; then
    echo "[KEEP] Existing case export: $CASE_OUTPUT"
else
    # Prefer a three-repeat Top-10 success. If none exist, still export bug 0
    # as a diagnostic example, without claiming successful localization.
    CASE_BUG="$("${PYTHON[@]}" - "$OUTPUT" <<'PY'
import csv, sys
from pathlib import Path
with (Path(sys.argv[1]) / 'three_repeat_details.tsv').open() as f:
    rows = [r for r in csv.DictReader(f, delimiter='\t') if r['method'] == 'ProFL']
print(next((r['bugset'] for r in rows if r['Top-10'] == '1'), '0'))
PY
)"
    CASE_TEMP="$(mktemp -d "${CASE_OUTPUT}.tmp.XXXXXX")"
    "${PYTHON[@]}" scripts/export_paper_case.py --results "$OUTPUT" \
        --bug "$CASE_BUG" --output "$CASE_TEMP/case"
    mv -- "$CASE_TEMP/case" "$CASE_OUTPUT"
    rmdir -- "$CASE_TEMP"
fi
printf '[DONE] Tables and figures: %s\n[CASE] %s\n[LOG] %s\n' "$OUTPUT" "$CASE_OUTPUT" "$DRIVER_LOG"
