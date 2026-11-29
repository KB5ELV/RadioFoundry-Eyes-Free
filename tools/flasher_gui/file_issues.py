# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""File the fork's issues (issue_text.py) on github.com/xunyuw/RadioFoundry, or list what is there.

  tools/flasher_gui/file_issues.py --check          what would be filed, and what already exists
  tools/flasher_gui/file_issues.py --post           file the missing ones

The token comes from the GH_TOKEN environment variable and is never written anywhere: these bodies are public the
moment they are posted, and a token in a file is a token in a commit. An issue whose title already exists is left
alone, so running --post twice files nothing twice.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "xunyuw/RadioFoundry"
API = "https://api.github.com/repos/" + REPO + "/issues"


def token():
    t = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not t:
        print("file_issues: set GH_TOKEN to a token with repo access (fine-grained, this repository, issues: write)",
              file=sys.stderr)
        sys.exit(2)
    return t


def call(method, url, tok, data=None):
    """One GitHub API call, made by curl: curl is on every host with a checkout of this tree, and its resolver worked
    where this Python's did not.

    The token goes into a temporary header file (curl's -H @file), never onto the command line: a process list shows
    arguments, and a token in an argument is a token in a shell history and in a crash report."""
    import shutil
    import subprocess
    import tempfile

    def curl_exe():
        """curl to run. The one Git for Windows puts on PATH needs DLLs beside it that a program started from Explorer
        does not have on its search path, and it then fails to resolve any host; Windows' own curl.exe needs none."""
        if os.name == "nt":
            native = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
            if os.path.isfile(native):
                return native
        return shutil.which("curl") or "curl"

    # newline="\n": Windows' text mode would end the line with \r\n, and curl takes the stray \r as part of the header
    # value, which GitHub answers with "Bad request".
    with open(tempfile.mktemp(suffix=".hdr"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Authorization: Bearer %s\n" % tok)
        cfg = f.name
    # The answer goes to a file, not to a pipe: curl's Windows schannel build sometimes reports (56) "server closed
    # abruptly" while a pipe holds a partial body, and a file got the whole 201 answer where a pipe did not.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        out = f.name
    body = None
    if data is not None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(data, f)
            body = f.name
    try:
        for attempt in range(4):
            # No --retry: on a POST curl would replay a request GitHub already took and file the issue twice; a GET
            # that could not resolve the host wrote nothing, and the loop below asks again.
            p = subprocess.run([curl_exe(), "-sS",
                                "-H", "@" + cfg, "-o", out, "-w", "%{http_code}",
                                # No -X GET: curl treats it as a custom request and a few networks answer it with a
                                # reset. The method comes from the data, and a GET has none.
                                "-H", "Accept: application/vnd.github+json"] +
                               (["-X", method, "-H", "Content-Type: application/json", "--data-binary", "@" + body]
                                if body else []) + [url],
                               capture_output=True, text=True, encoding="utf-8",
                               # A process with no console can leave curl without a valid stdin, and its resolver then
                               # fails with (6) on a host that resolves fine.
                               stdin=subprocess.DEVNULL)
            # (6) is "could not resolve host": a GET that failed this way wrote nothing, so it is safe to ask again.
            # A POST never is: GitHub may have taken it before the connection dropped.
            if method != "GET" or p.returncode != 6 or attempt == 3:
                break
            time.sleep(2.0)
        with open(out, encoding="utf-8", errors="replace") as f:
            text = f.read()
    finally:
        os.unlink(cfg)
        os.unlink(out)
        if body:
            os.unlink(body)
    # A body that parses is the answer, whatever curl says about closing the connection. A POST whose answer was lost
    # is recovered by the caller, which looks the title up before filing it again.
    try:
        got = json.loads(text or "{}")
    except ValueError:
        got = None
    if got is None:
        print("file_issues: %s %s: no JSON (curl %d: %s): %s"
              % (method, url, p.returncode, p.stderr.strip(), text[:300]), file=sys.stderr)
        return None
    if isinstance(got, dict) and got.get("message") and "number" not in got:
        print("file_issues: %s %s: %s" % (method, url, got["message"]), file=sys.stderr)
        raise SystemExit(2)
    return got


def existing(tok):
    """Every issue title already in the repository (open and closed), so a re-run files nothing twice."""
    out, page = set(), 1
    # A timestamp keeps GitHub's response out of the caches between a POST and the GET that follows it within a second:
    # without it a freshly filed issue was missing from the list, and the run filed it a second time.
    stamp = "&t=%d" % time.time()
    while True:
        got = call("GET", "%s?state=all&per_page=100&page=%d%s" % (API, page, stamp), tok)
        if not got:
            return out
        out.update(i["title"] for i in got)
        if len(got) < 100:
            return out
        page += 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="say what would be filed")
    g.add_argument("--post", action="store_true", help="file the missing issues")
    a = ap.parse_args(argv)

    sys.path.insert(0, HERE)
    from issue_text import ISSUES
    tok = token()
    have = existing(tok)
    missing = [i for i in ISSUES if i["title"] not in have]
    for i in ISSUES:
        print("%-7s %s" % ("exists" if i["title"] in have else "new", i["title"]))
    if a.check:
        print("\n%d to file, %d already there" % (len(missing), len(ISSUES) - len(missing)))
        return 0
    for i in missing:
        got = call("POST", API, tok, {"title": i["title"], "body": i["body"], "labels": i["labels"]})
        num = got.get("number") if isinstance(got, dict) else None
        if num is None:
            # A POST whose answer was lost may still have filed the issue. The next run's existing() is what decides:
            # two copies of the same issue on a public tracker are worse than a pause, so nothing is re-posted here.
            print("file_issues: %r: no answer; it may or may not be filed, check and run --post again" % i["title"],
                  file=sys.stderr)
            continue
        print("filed #%d %s" % (num, i["title"]))
        if i.get("state") == "closed":
            # A fixed issue is closed with its fix named, not left open as a standing complaint.
            call("PATCH", "%s/%d" % (API, num), tok, {"state": "closed", "state_reason": "completed"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
