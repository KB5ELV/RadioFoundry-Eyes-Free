#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
#
# Builds and packages every releasable board of one toolchain (docs/dev/release.md): each board whose board.toml has
# [status] release = "stable", its default image and each build option value's image (tools/boards.py builds), each
# packaged by tools/release.py into OUT. release.yml runs it once per toolchain, through the csky-elf image's run.sh
# for C-SKY, so it needs only sh, make, git and a Python 3.11 or later.
#
#   tools/release_build.sh --toolchain arm --version v26.11 --out dist
#
# Prints "no releasable board" and exits 0 when the toolchain has none.
set -eu
cd "$(dirname "$0")/.."
TOOLCHAIN="" VERSION="" OUT=""
while [ $# -gt 0 ]; do
	case $1 in
	--toolchain) TOOLCHAIN=$2; shift 2 ;;
	--version) VERSION=$2; shift 2 ;;
	--out) OUT=$2; shift 2 ;;
	*) echo "usage: $0 --toolchain T --version V --out DIR" >&2; exit 2 ;;
	esac
done
[ -n "$TOOLCHAIN" ] && [ -n "$VERSION" ] && [ -n "$OUT" ] || { echo "usage: $0 --toolchain T --version V --out DIR" >&2; exit 2; }
PY=$(tools/rfoundry_python.sh)	# the registry reads TOML
# A tag must be a release name (tools/release_version.py: vYY.M[.N][bN]); the image shows it (RELEASE=, the
# Makefile's RFOUNDRY_RELEASE). A pull request's or a manual run's dev-<commit> builds show the commit
case $VERSION in
dev-*) RELEASE="" ;;
*) "$PY" tools/release_version.py check "$VERSION" || exit 2; RELEASE=$VERSION ;;
esac
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 4)}

boards=$("$PY" tools/boards.py list --toolchain "$TOOLCHAIN" --release stable --comma)
[ -n "$boards" ] || { echo "release_build: no releasable board on toolchain $TOOLCHAIN"; exit 0; }
echo "release_build: $TOOLCHAIN: $boards"
builds=$(mktemp)
trap 'rm -f "$builds"' EXIT
for b in $(echo "$boards" | tr , ' '); do
	# The make words this board's released image is built with ([release] make): a board whose Chinese ships with it
	# is released as a Chinese build. Both halves take them, so the image and its manifest agree (the manifest is what
	# the tools read to decide whether Chinese is in the build). Empty: the default configuration
	rel_words=$("$PY" tools/boards.py builds "$b" --release-make)
	rel_defines=""
	# Only the CONFIG_ words go to release.py --define: it describes the manifest's switch list, and a setting like
	# LTO=1 is a make variable it does not take (it refused one and stopped the Arm job, release v26.12.5)
	for w in $rel_words; do
		case ${w%%=*} in CONFIG_*) rel_defines="$rel_defines --define $w" ;; esac
	done
	# the default image (in its release configuration), then each build option value's ("name VAR=value...",
	# tools/boards.py builds). Every image of the board takes the release words: a build option changes the band or the
	# power stage, not what the image carries, so a Chinese release's VHF or 10 W image is Chinese too (the two used to
	# be built with the board's default configuration and shipped English beside the Chinese default image). The words
	# go to make and to release.py's --define; the args column alone goes to --build-option
	{ echo default; "$PY" tools/boards.py builds "$b"; } > "$builds"
	while read -r name args <&3; do
		opts=""
		for a in $args; do opts="$opts --build-option $a"; done
		echo "== $b $name"
		# shellcheck disable=SC2086
		make BOARD="$b" RELEASE="$RELEASE" $rel_words $args -j"$JOBS"
		# shellcheck disable=SC2086
		"$PY" tools/release.py --board "$b" $opts --version "$VERSION" --out "$OUT" $rel_defines
	done 3< "$builds"
done
