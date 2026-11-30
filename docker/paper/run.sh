#!/usr/bin/env bash
# Host-side Docker launcher. No simulator dependencies required on the host.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${IBEX_PAPER_IMAGE:-ibex-paper:verilator-5.038}"
BUILD_JOBS="$(python3 -c 'import os; print(min(2, len(os.sched_getaffinity(0))))')"
BUILD_ONLY=0
REBUILD=0
CPUS="$(python3 -c 'import os; print(min(4, max(1, len(os.sched_getaffinity(0)) // 4)))')"
JOBS=1
OUTPUT="$ROOT/logs/paper-docker"
FORWARD=()
PILOT_ONLY=0
SKIP_PILOT=0
usage() {
    cat <<'HELP'
Usage: bash scripts/run_paper_experiments.sh [options]
Builds the Docker image if missing, then runs the complete paper protocol inside
it. Verilator is fixed at 5.038. The SBFL source is unchanged.

  --cpus N          Total allowed CPU cores (default: quarter of affinity, max 4)
  --jobs N          Concurrent bug cases (default: 1; <= cpus)
  --output DIR      Host result directory (default: logs/paper-docker)
  --pilot-only      Only run and aggregate the bug-0 pilot
  --skip-pilot      Skip pilot, run the full suite
  --plan-only       Only generate protocol plans inside the container
  --image TAG       Docker image tag (default: ibex-paper:verilator-5.038)
  --rebuild-image   Rebuild the image before running
  --build-only      Build/check the image without running experiments
  --build-jobs N    Compilation jobs while building the image (default: 2)
  -h, --help        Show this help

Host requirements: Docker Engine access, Bash, Python 3, initialized repository
and SBFL submodule. First build needs network access. Outputs belong to your UID.
Example: bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2
HELP
}
while (($#)); do
    case "$1" in
        --cpus|--jobs|--output|--image|--build-jobs)
            if (($# < 2)) || [[ -z "$2" ]]; then echo "Missing value for $1" >&2; exit 2; fi
            case "$1" in
                --cpus) CPUS="$2" ;; --jobs) JOBS="$2" ;; --output) OUTPUT="$2" ;;
                --image) IMAGE="$2" ;; --build-jobs) BUILD_JOBS="$2" ;;
            esac
            shift 2 ;;
        --pilot-only) PILOT_ONLY=1; FORWARD+=("$1"); shift ;;
        --skip-pilot) SKIP_PILOT=1; FORWARD+=("$1"); shift ;;
        --plan-only) FORWARD+=("$1"); shift ;;
        --rebuild-image) REBUILD=1; shift ;;
        --build-only) BUILD_ONLY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done
python3 - "$CPUS" "$JOBS" "$BUILD_JOBS" <<'PY'
import os, sys
try:
    cpus, jobs, build_jobs = map(int, sys.argv[1:])
    assert 1 <= jobs <= cpus <= len(os.sched_getaffinity(0))
    assert 1 <= build_jobs <= len(os.sched_getaffinity(0))
except (ValueError, AssertionError):
    sys.exit('Require 1 <= jobs <= cpus <= available CPUs and a valid build-jobs count')
PY
if ((PILOT_ONLY && SKIP_PILOT)); then
    echo '--pilot-only and --skip-pilot cannot be combined' >&2
    exit 2
fi
if [[ "$(uname -m)" != x86_64 ]]; then
    echo '[ERROR] This image bundles an x86_64 RISC-V toolchain; use an x86_64 server.' >&2
    exit 1
fi
command -v docker >/dev/null
docker info >/dev/null
if [[ ! -f "$ROOT/dv/verilator/simple_system_sbfl/sbfl/Cargo.toml" ]]; then
    echo '[ERROR] SBFL submodule missing; initialize/copy it first.' >&2
    exit 1
fi
if ((REBUILD)) || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "[BUILD] $IMAGE; compilation jobs=$BUILD_JOBS"
    docker build --build-arg "BUILD_JOBS=$BUILD_JOBS" -t "$IMAGE" "$ROOT/docker/paper"
fi
if ((BUILD_ONLY)); then
    docker run --rm "$IMAGE" bash -c \
        'test "$(verilator --version | awk '\''{print $2}'\'')" = 5.038 && verilator --version && cat /opt/paper-toolchain.txt'
    exit 0
fi
OUTPUT="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).expanduser().resolve())' "$OUTPUT")"
mkdir -p "$(dirname -- "$OUTPUT")"
CACHE="$ROOT/logs/.paper-docker-cache"
mkdir -p "$CACHE"/{cargo,uv,venv,home,target,tmp} "$ROOT/target"
CPUSET="$(python3 - "$CPUS" <<'PY'
import os, sys
print(','.join(map(str, sorted(os.sched_getaffinity(0))[:int(sys.argv[1])])))
PY
)"
IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
# Preserve the repository's absolute path: existing git metadata and run plans
# continue to refer to the same mounted source tree. Cache mounts hide host builds.
MOUNTS=(--mount "type=bind,src=$ROOT,dst=$ROOT"
        --mount "type=bind,src=$CACHE,dst=/experiment-cache"
        --mount "type=bind,src=$CACHE/target,dst=$ROOT/target")
OUTPUT_PARENT="$(dirname -- "$OUTPUT")"
if [[ "$OUTPUT_PARENT" == / ]]; then
    echo '[ERROR] Put output in a dedicated directory, e.g. /data/results/paper.' >&2
    exit 2
fi
# Use a fixed mount destination so --output /opt/results/paper cannot hide
# the image's /opt toolchains. Sibling pilot/driver/case directories persist too.
MOUNTS+=(--mount "type=bind,src=$OUTPUT_PARENT,dst=/paper-output")
CONTAINER_OUTPUT="/paper-output/$(basename -- "$OUTPUT")"
echo "[OUTPUT] $OUTPUT"
echo "[DOCKER] image=$IMAGE id=$IMAGE_ID cpuset=$CPUSET jobs=$JOBS"
exec docker run --rm --init --user "$(id -u):$(id -g)" \
    --cpuset-cpus "$CPUSET" "${MOUNTS[@]}" --workdir "$ROOT" \
    --env IBEX_PAPER_IN_DOCKER=1 --env "IBEX_PAPER_IMAGE_ID=$IMAGE_ID" \
    --env "IBEX_HOME=$ROOT" --env HOME=/experiment-cache/home \
    --env CARGO_HOME=/experiment-cache/cargo --env UV_CACHE_DIR=/experiment-cache/uv \
    --env UV_PROJECT_ENVIRONMENT=/experiment-cache/venv \
    --env TMPDIR=/experiment-cache/tmp --env CARGO_BUILD_JOBS=1 \
    --env RAYON_NUM_THREADS=1 --env OMP_NUM_THREADS=1 --env MAKEFLAGS=-j1 \
    "$IMAGE" bash scripts/run_paper_experiments.sh \
    --cpus "$CPUS" --jobs "$JOBS" --output "$CONTAINER_OUTPUT" "${FORWARD[@]}"
