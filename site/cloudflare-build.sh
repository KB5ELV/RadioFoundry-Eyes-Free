#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
# The web site's build on Cloudflare Pages (docs/dev/website.md, Hosting): the Pages project runs this from the
# repository root on each push to main and writes the site to build/site.
#   site/cloudflare-build.sh
set -eu
cd "$(dirname "$0")/.."
python3 -m pip install -q -r site/requirements.txt
# the newest release's images for the flasher, from the public API, and a newer pre-release's name (a bN tag), which
# the flasher offers as an opt-in version link. No release yet is fine: the flasher then builds main. Any other failure
# stops the build, so a deployment never loses the images by accident
mkdir -p build/dist
# Without a token the API allows 60 requests an hour per address, and the Pages builders share theirs, so a build can
# get 403 "rate limit exceeded". GITHUB_TOKEN (a read-only token in the Pages project's variables) raises that to 5000;
# without one, a rate limit is retried for about a minute before the build fails
python3 - build/dist build/dist-beta <<'EOF'
import importlib.util, json, os, re, subprocess, sys, time, urllib.error, urllib.request
spec = importlib.util.spec_from_file_location("release_version", "tools/release_version.py")
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)
# owner/name of the repository this checkout came from: a fork's Pages project must offer its own releases, or the
# page would install the upstream's firmware on a visitor's radio while showing the fork's docs
repo_slug = ""
try:
	out = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=20).stdout.strip()
	m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?$", out)
	repo_slug = m.group(1) if m else ""
except (OSError, subprocess.SubprocessError):
	repo_slug = ""
# The releases this build offers: the project's own repository, or the one this checkout came from (a fork's Pages
# project serves its fork's releases). RFOUNDRY_RELEASE_REPO overrides either, as owner/name
api = "https://api.github.com/repos/%s/releases?per_page=30" % (
	os.environ.get("RFOUNDRY_RELEASE_REPO") or repo_slug or "RadioFoundry/RadioFoundry")
headers = {"Accept": "application/vnd.github+json"}
if os.environ.get("GITHUB_TOKEN"):
	headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
for attempt in range(4):
	try:
		rels = json.load(urllib.request.urlopen(urllib.request.Request(api, headers=headers), timeout=60))
		break
	except urllib.error.HTTPError as e:
		if e.code not in (403, 429) or attempt == 3:
			if e.code in (403, 429):
				print("GitHub API rate limit: set GITHUB_TOKEN in the Pages project (site/cloudflare-build.sh)")
			raise
		print("GitHub API %d, retrying" % e.code)
		time.sleep(10 * (attempt + 1))
# by release name (tools/release_version.py), never drafts; a tag that isn't a release name is not offered
named = {r["tag_name"]: r for r in rels if not r.get("draft") and rv.parse(r["tag_name"]) is not None}
# The default install is the newest release of the repository this page documents. On the project's own repository
# a fork's name (v26.11-bi4aoq) never becomes it, whatever its GitHub prerelease flag says, so someone else's build
# is not offered as the official download. A fork's Pages project serves its own builds: there the suffixed name is
# that repository's release, and it is what the page installs (docs/dev/website.md, Hosting)
repo = os.environ.get("RFOUNDRY_RELEASE_REPO") or repo_slug or "RadioFoundry/RadioFoundry"
repo_own = repo.lower() != "radiofoundry/radiofoundry"
stable = rv.newest([t for t, r in named.items() if not r.get("prerelease")], own_only=not repo_own)
beta = rv.newest([t for t in named if t != stable and (named[t].get("prerelease") or rv.is_fork(t))])
if beta and stable and rv.parse(beta) < rv.parse(stable):
	beta = None
with open(sys.argv[2], "w") as f:
	f.write(beta or "")
print("beta", beta or "none")
if not stable:
	print("no release yet")
	sys.exit(0)
print("release", stable)
for a in named[stable]["assets"]:
	if a["name"].startswith("rfoundry-"):
		urllib.request.urlretrieve(a["browser_download_url"], os.path.join(sys.argv[1], a["name"]))
		print("release asset", a["name"])
EOF
# The links the pages carry (the Windows pack's release page, issues, the source) must point at the repository this
# deployment came from: a fork's Pages project serves the fork, and site/build.py's default is the project's address.
# A Pages checkout's origin carries the build's installation token (https://x-access-token:ghs_...@github.com/owner/name),
# which the pages publish in data/site.json and every link: the owner/name alone is taken, never the credentials, and a
# token-shaped value that gets through anyway still ends in the project's own address rather than on a live page.
REPO_SLUG=$(git remote get-url origin 2>/dev/null | sed -E 's#^[a-z+]+://[^@/]*@#https://#; s#^git@([^:]+):#https://\1/#; s#\.git$##; s#/+$##' | sed -nE 's#^https://github\.com/([^/]+/[^/]+)$#\1#p')
case "$REPO_SLUG" in
""|*x-access-token*|*ghs_*|*ghp_*|*github_pat_*) REPO_SLUG=radiofoundry/radiofoundry ;;
esac
python3 site/build.py --strict --out build/site --firmware build/dist --beta "$(cat build/dist-beta)" \
	--repo-url "${RFOUNDRY_REPO_URL:-https://github.com/$REPO_SLUG}" \
	--ref "${CF_PAGES_COMMIT_SHA:-main}"
# The token must not reach the published tree by any other route (a generated page, a data file): refuse the deploy
if grep -rlE 'x-access-token|ghs_[A-Za-z0-9]{8}|ghp_[A-Za-z0-9]{8}|github_pat_' build/site >/dev/null 2>&1; then
	echo "cloudflare-build: a credential reached build/site, refusing to deploy:" >&2
	grep -rlE 'x-access-token|ghs_[A-Za-z0-9]{8}|ghp_[A-Za-z0-9]{8}|github_pat_' build/site | head -5 >&2
	exit 1
fi
