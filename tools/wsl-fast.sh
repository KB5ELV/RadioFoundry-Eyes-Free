#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
#
# Run a build of this checkout on WSL's own filesystem instead of the Windows drive.
#
# WSL2 reaches C: and D: through 9p: every stat and every file read crosses the VM boundary, and a checkout that
# spends one second of CPU in `make` waits about a hundred seconds for it (measured: `make BOARD=dm1701 print-config`,
# 0.14 s on the WSL disk, 1 min 42 s on /mnt/d). Copying the tracked files to ~/RadioFoundry and building there is
# what makes tools/ci.sh, boards.py and the host tests usable at all.
#
#   tools/wsl-fast.sh sync                 mirror the tracked files (and third_party) to ~/RadioFoundry
#   tools/wsl-fast.sh make BOARD=dm1701     run make in the mirror
#   tools/wsl-fast.sh sh -c 'tools/ci.sh'   run any command in the mirror
#   tools/wsl-fast.sh pull                 copy build output and the docs back into this checkout
#
# Run it from Windows: `wsl -d Ubuntu -e bash tools/wsl-fast.sh sync`. The mirror keeps its own build/ trees, so a
# second call is fast. Only tracked files and third_party go across; build/, dist/, .git stay on the Windows side
# (the mirror is not a git checkout: a command that needs git history runs on the Windows side or in a worktree).
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
DST=${RFOUNDRY_WSL_MIRROR:-$HOME/RadioFoundry}

sync_files() {
	mkdir -p "$DST"
	cd "$SRC"
	# tracked files: the source, the build system, the tests and the docs. -a keeps modes, which scripts need
	git ls-files -z | rsync -a --delete-missing-args --from0 --files-from=- . "$DST/" 2>/dev/null ||
		git ls-files -z | rsync -a --from0 --files-from=- . "$DST/"
	# the submodules: a worktree's checkout has them as directories, and the build reads them
	if [ -d "$SRC/third_party" ]; then
		rsync -a --delete "$SRC/third_party/" "$DST/third_party/"
	fi
	# generated files the tree carries (the board registry, the language tables): tracked, so above; the ones a
	# build writes are the mirror's own
	echo "wsl-fast: synced $SRC -> $DST"
}

pull_files() {
	[ -d "$DST" ] || { echo "wsl-fast: no mirror at $DST (run sync)" >&2; exit 2; }
	# what a build or a generator wrote that belongs in the Windows checkout: the docs blocks and the images
	for f in docs/feature-matrix.md docs/spec/radios.md docs/user/23-radios.md README.md \
		 .github/ISSUE_TEMPLATE/bug_report.yml; do
		[ -f "$DST/$f" ] && cp "$DST/$f" "$SRC/$f"
	done
	[ -d "$DST/out" ] && rsync -a "$DST/out/" "$SRC/out/" 2>/dev/null || true
	echo "wsl-fast: pulled the generated docs back into $SRC"
}

case ${1:-} in
sync) sync_files ;;
pull) pull_files ;;
make)
	shift
	[ -d "$DST" ] || sync_files
	exec make -C "$DST" "$@"
	;;
sh)
	shift
	[ -d "$DST" ] || sync_files
	exec sh -c "cd '$DST' && $*"
	;;
*)
	echo "usage: $0 {sync|pull|make ARGS...|sh COMMAND}" >&2
	exit 2
	;;
esac
