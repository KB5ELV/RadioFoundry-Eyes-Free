# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The Chinese glyph row: `rfoundry font` writes it through the flash stub (CONFIG_CJK_FONT_IN_FLASH,
docs/dev/translating.md, docs/spec/stub-stm32f4.md).

The row lives in the data flash, which the debug link cannot read, so the tool is the only judge of its contents: it
verifies every sector by CRC as it writes, and --check reads the row back against the blob. What this test adds is the
part no host test can reach -- that the command enters the stub on a radio that is RUNNING RadioFoundry, and that it
leaves the radio in its firmware again.

Both were wrong, and an owner found both before this test existed (2026-12-02):
  - without --rfoundry-enter, stubtool waits for a boot-ROM stub that a running radio never leaves behind: the port
    never comes back, and the run ends in "the stub's USB port did not come back within 20 s";
  - without --boot reset, the radio stays in the stub, which has no power switch: it hangs on the flashing screen and
    only a battery pull starts it.

Pass criteria:
- test_cjk_font_write: the radio reports a CJK table with in_flash=1 (a Chinese build of a board whose board.toml has a
  [flash.stub] font row) and the blob's .json names the same glyph count and index hash; `rfoundry font --check` then
  `rfoundry font` both exit 0; the radio answers its debug link and reports its own version again afterwards (out of
  the stub, whose HELLO is "C7STUB" and which has no VERSION op).
- Skips: not_built when the build has no CJK table or keeps its glyphs in the image; bench when the blob or its
  record is missing (make one with tools/cjkfont.py --gb2312 --out-bin FILE).

The row is left holding the blob, which is what a Chinese build wants there. Nothing else on the radio changes, and
nothing is transmitted.
"""
import contextlib
import io
import json
import os

import pytest

from rfoundry_hil import ROOT, skip

# The blob and the record tools/cjkfont.py --out-bin writes beside it. The run's --cjk-blob wins, else the environment,
# else the usual build directory: a bench that never built one skips rather than making tables it cannot check
BLOB_ENV = "RFOUNDRY_HIL_CJK_BLOB"
DEFAULT_BLOB = os.path.join(ROOT, "build", "cjk.bin")


def blob_path(pytestconfig):
    path = (pytestconfig.getoption("--cjk-blob") or os.environ.get(BLOB_ENV) or DEFAULT_BLOB)
    return os.path.abspath(os.path.expanduser(path))


def blob_record(path):
    meta = path + ".json"
    if not os.path.isfile(path):
        skip("bench", "no CJK glyph blob at %s: build one with tools/cjkfont.py --gb2312 --out-bin FILE, or pass "
                      "--cjk-blob FILE" % path)
    if not os.path.isfile(meta):
        skip("bench", "%s has no .json: tools/cjkfont.py --out-bin writes the record the radio's index is checked "
                      "against" % path)
    with open(meta, encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.feature("cjk_font_in_flash")
def test_cjk_font_write(radio, pytestconfig):
    table = radio.link.font_table()
    if not table:
        skip("not_built", "this build has no CJK table (CONFIG_CJK_GLYPHS is off)")
    if not table.get("in_flash"):
        skip("not_built", "its glyphs are in the image (CONFIG_CJK_FONT_IN_FLASH is off): there is no data-flash row")
    path = blob_path(pytestconfig)
    meta = blob_record(path)
    # The tool refuses a blob from another run before it touches the radio. Checking it here too means a failure names
    # the file and the two numbers rather than the write
    assert int(meta.get("glyphs") or 0) == table["glyphs"], (
        "%s holds %s glyphs and the radio's firmware was built for %s: both come from one run of tools/cjkfont.py"
        % (path, meta.get("glyphs"), table["glyphs"]))
    assert int(str(meta.get("index_hash") or "0x0"), 0) == table.get("index_hash"), (
        "%s was built with index hash %s and the radio reports 0x%08X: both come from one run of tools/cjkfont.py"
        % (path, meta.get("index_hash"), table.get("index_hash", 0)))
    board = radio.version().get("board")
    from rfoundry_hil import board_id
    board = board_id(board)
    if not board:
        skip("state", "the radio does not name a board this checkout has: pass a firmware whose VERSION board= is one")

    # rfoundry font in this process: the argv it builds is the behaviour under test, and a subprocess would hide it
    from rfoundry import cli
    port = radio.port
    radio.close()	# the stub takes the port over: a serial hub takes one client at a time

    def run(*extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = cli.main(["font", path, "--board", board, "--port", port] + list(extra))
        return rc, out.getvalue()

    try:
        # Read first: a row that already holds this blob is the passing state, and this says so instead of writing
        rc, text = run("--check")
        assert rc == 0, "--check exited %d: it reads the row back and compares it with the blob\n%s" % (rc, text)
        # Then the write. 0 sectors written is a pass: only the sectors whose CRC differs are programmed, so a row
        # that already holds the blob verifies and writes nothing
        rc, text = run()
        assert rc == 0, "rfoundry font exited %d\n%s" % (rc, text)
    finally:
        # Out of the stub, back on its debug link: the port name can be new (a re-enumeration hands out the next
        # number), which is why this goes through reconnect() and not the port it started on
        radio.reconnect(timeout=45.0, what="the font write")
    # The stub has no VERSION op and its HELLO is "C7STUB": a version answer is the firmware, running again
    v = radio.version(fresh=True)
    assert v.get("board"), "no VERSION from the radio after the write: it is still in the stub"
    assert radio.link.font_table().get("glyphs") == table["glyphs"], "the table the radio reports changed"
