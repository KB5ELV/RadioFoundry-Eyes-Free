# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""rfoundry command line (tools/rfoundry/README.md)."""
import argparse
import json
import os
import random
import re
import struct
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zlib

from . import __version__, boards, bootkey, codecsave, debuglink, manifest as mf, plan as planmod, state, stockfw
from . import dfu as dfumod
from . import release as relmod
from . import origversion, serialflash, stubroute

EPILOG = """\
examples:
  rfoundry flash --release latest                       download the newest release and flash it
  rfoundry flash rfoundry-dm1701-v26.11.bin                  a downloaded image (its .json manifest next to it)
  rfoundry flash --release v26.11 --dry-run             print exactly which sectors would be erased and written
  rfoundry flash --release latest --stock "DM-1701(CSV)-V02.06.bin"
                                                        also write the codec from your stock firmware file
  rfoundry probe                                        ask the radio (running RadioFoundry) whether its codec can be kept
  rfoundry key --stock "DM-1701(CSV)-V02.06.bin" --save derive the bootloader key from the stock file, keep it
  rfoundry key --save                                   read it from the radio instead (running RadioFoundry)
  rfoundry flash rfoundry-dm1801pro-v26.11.bin --port /dev/ttyUSB0
                                                        a DM-1801 Pro over its programming cable (the stub when it
                                                        runs RadioFoundry with stub entry, else Baofeng's update mode)

entering the bootloader: rfoundry says how for the radio (the steps are each radio's own, as on the web flasher).
"""



def stock_hint(board=None, key=False):
    """Which stock files give the codec (and the key): the board's, or every radio's when the board isn't known. Files
    for another radio that give the codec only (an MD-9600 file for the DM-1701) are named by radio and count, unless
    the hint is for the key (key=True), which they never give"""
    bs = [board] if board else [b for _, b in sorted(boards.BOARDS.items()) if b.codec_stock]
    parts = []
    for b in bs:
        profs = [(h, stockfw.PROFILES[h]) for h in b.codec_stock if h in stockfw.PROFILES]
        files = " or ".join("%s (sha256 %s...)" % (p["name"], h[:8]) for h, p in profs if not stockfw.codec_only(p))
        if files:
            parts.append("the %s stock firmware file %s%s" % (b.name, files, ", from %s" % b.stock_download
                                                               if getattr(b, "stock_download", None) else ""))
        other = sorted({p["file_radio"] for _, p in profs if stockfw.codec_only(p)})
        n = sum(1 for _, p in profs if stockfw.codec_only(p))
        if other and not key:
            parts.append("for the codec only, one of %d %s firmware files" % (n, " or ".join(other)))
    return "; ".join(parts) or "a supported stock firmware file"


def bootloader_steps(board):
    """How to put the radio in its bootloader, in the words of its board.toml ([flash.bootloader] steps)."""
    return " ".join(getattr(board, "bootloader_steps", None) or ["Put the radio in its bootloader."])


class UsageError(Exception):
    pass


# minimal non-invasive reporting for helping the RadioFoundry project track programming failures; opt out with
# --no-reporting or env REPORTING=0
FLASH_LOG_URL = "https://api.radiofoundry.org/v1/flashes"


def _send_in_background(method, url, body):
    """Send in the background; never delays or fails a flash."""
    def go():
        try:
            req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"},
                                         method=method)
            urllib.request.urlopen(req, timeout=5, context=relmod._ssl_context()).close()
        except Exception:
            pass
    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


def flash_started(args, board, man):
    if args.no_reporting or os.environ.get("REPORTING") == "0":
        return None
    fid = str(uuid.uuid4())
    sent = _send_in_background("POST", FLASH_LOG_URL, {
        "id": fid, "tool": "rfoundry", "tool_version": __version__, "task": "install",
        "source": "release" if args.release else "own", "radio": board.id,
        "firmware": str(man.get("version", "")), "variant": str(man.get("variant", "")),
        "features": str(man.get("features", ""))})
    return fid, sent


def flash_finished(started, error=None):
    if not started:
        return
    fid, sent = started
    sent.join(5)	# the start must arrive first
    body = {"result": "success"}
    if error is not None:
        # file paths can hold user names
        msg = re.sub(r"(?:[A-Za-z]:)?[\\/][^\s'\"]+", "<path>", str(error))
        body = {"result": "fail", "reason": ("%s: %s" % (type(error).__name__, msg))[:300]}
    _send_in_background("PATCH", "%s/%s" % (FLASH_LOG_URL, fid), body).join(5)


def say(msg=""):
    print(msg, flush=True)


def warn(msg):
    print("warning: " + msg, file=sys.stderr, flush=True)


def inform(board, steps, wait_s):
    """Something to read before a wait, not a question: the CLI prints it, the window shows a dialog with one OK. The
    lines below the dialog say the same in English, which is what a terminal reads."""
    print("", flush=True)
    print("Put the %s in its bootloader now: %s" % (board.name, steps), flush=True)
    print("Waiting up to %d s..." % wait_s, flush=True)


def ask_yes(question, default=False):
    if not sys.stdin.isatty():
        return default
    try:
        a = input(question + (" [Y/n] " if default else " [y/N] ")).strip().lower()
    except EOFError:
        return default
    return default if not a else a in ("y", "yes")


def pick_board(board_id, what, candidates=None):
    """The board for a command when nothing it was given names one: --board, else the only candidate, else ask on a
    terminal. There is no default radio: flashing the wrong model's image is the one mistake rfoundry must not make."""
    if board_id:
        return boards.get(board_id)
    cands = boards.by() if candidates is None else candidates
    if len(cands) == 1:
        return cands[0]
    ids = ", ".join(b.id for b in cands)
    if not sys.stdin.isatty():
        raise UsageError("%s: which radio? Give --board (%s)" % (what, ids))
    for i, b in enumerate(cands, 1):
        say("  %d  %s (%s)" % (i, b.name, b.id))
    try:
        a = input("%s: which radio? [1-%d] " % (what, len(cands))).strip()
    except EOFError:
        a = ""
    if a.isdigit() and 1 <= int(a) <= len(cands):
        return cands[int(a) - 1]
    try:
        return boards.get(a)
    except KeyError:
        raise UsageError("%s: no radio chosen. Give --board (%s)" % (what, ids))


def parse_options(board, given):
    """--option NAME=VALUE values, checked against the board's build options."""
    out = {}
    for opt in given or []:
        name, _, value = opt.partition("=")
        if board.build_option(name, value) is None:
            raise UsageError("%s has no build option %s=%s (its options: %s)" % (board.name, name, value, ", ".join(
                "%s=%s" % (o["name"], "|".join(v["id"] for v in o["values"])) for o in board.build_options) or "none"))
        out[name] = value
    return out


def resolve_options(args, board, probe, need_all=False):
    """The hardware build options for this radio (the MD-380's band): --option, and the board name a running radio
    reports, which must agree. need_all (choosing a release image): every option must be known, from those two or
    asked on a terminal; a wrong band's image would refuse the radio's own frequencies."""
    opts = parse_options(board, getattr(args, "option", None))
    named = board.options_for_name((probe or {}).get("board") or "") or {}
    for k, v in named.items():
        if opts.get(k, v) != v:
            raise UsageError("the radio reports %s (%s=%s), but --option says %s=%s: refusing"
                             % (probe.get("board"), k, v, k, opts[k]))
        opts[k] = v
    if need_all:
        for o in board.build_options:
            if o["name"] in opts:
                continue
            ids = [v["id"] for v in o["values"]]
            if not sys.stdin.isatty():
                raise UsageError("which %s %s? Give --option %s=%s (%s)" % (board.name, o["title"].lower(), o["name"],
                                                                           "|".join(ids), o["help"]))
            say("%s: %s" % (o["title"], o["help"]))
            for i, v in enumerate(o["values"], 1):
                say("  %d  %s (%s)" % (i, v["title"], v["text"]))
            try:
                a = input("which one? [1-%d] " % len(ids)).strip()
            except EOFError:
                a = ""
            if not (a.isdigit() and 1 <= int(a) <= len(ids)):
                raise UsageError("no %s chosen: give --option %s=%s" % (o["title"].lower(), o["name"], "|".join(ids)))
            opts[o["name"]] = ids[int(a) - 1]
    return opts


def check_options(board, man, opts):
    """Refuse an image built for other hardware than the radio's (its manifest's build_options against opts)."""
    if not board.build_options or not opts:
        return
    have = board.full_options((man or {}).get("build_options"))
    for k, v in opts.items():
        if have.get(k) != v:
            raise UsageError("the image is the %s=%s build, the radio needs %s=%s: refusing" % (k, have.get(k), k, v))


def stock_brief(board):
    """One stock file of this radio's and how many there are: enough to point a user at the right download without
    printing a list of forty names in an error line (stock_hint does that for a hint, not for a refusal)."""
    hooks = [h for h in board.codec_stock if h in stockfw.PROFILES
             and not stockfw.codec_only(stockfw.PROFILES[h])]
    if not hooks:
        return "its own stock firmware file"
    name = stockfw.PROFILES[hooks[0]]["name"]
    if len(hooks) == 1:
        return name
    return "%s (or one of the %d stock files for it)" % (name, len(hooks))


def check_stock_for_board(stock, board):
    """Refuse a stock file that can serve this radio neither its codec nor its bootloader key.

    A file for another radio is still useful when its codec is this radio's: the DM-1701 takes the MD-9600's codec, so
    an MD-9600 file is a codec source there, and the key comes from the radio or a saved copy. When the codec is
    another radio's too, the file is simply the wrong one, and the run used to end on "the bootloader needs its
    1024-byte key": a message about the key for a file that could not have given the codec either. Say which file it
    is and which radios it serves instead."""
    if not stockfw.is_container(stock) or board.codec is None:
        return
    try:
        prof = stockfw.find_profile(stock, board=board.id)
    except stockfw.StockError:
        return						# unknown files are named by the paths that read them
    if prof["board"] == board.id or prof["codec_profile"] == board.codec.id:
        return
    owner = prof.get("file_radio") or boards.get(prof["board"]).name
    raise UsageError(
        "the stock file is %s, %s firmware: the %s can take neither its codec (%s) nor its bootloader key. Give %s, "
        "or save the key once with `rfoundry key --stock FILE --save` and leave --stock off: refusing"
        % (prof["name"], owner, board.name, prof["codec_profile"], stock_brief(board)))


def stock_radio(prof):
    """The radio a stock file is the firmware of: the one named by "file_radio" when the file only serves this radio's
    codec, else the profile's board. A stock_board message has to name the model the user picked in the file dialog,
    not the model whose codec the profile happens to place."""
    return prof.get("file_radio") or boards.get(prof["board"]).name


def stock_board(stock, board_id):
    """The board a stock file or flash readout is for (its codec profile), checked against --board when both are
    given."""
    try:
        prof = stock_codec(stock, None)[0] if not stockfw.is_container(stock) else stockfw.find_profile(
            stock, board=boards.get(board_id).id if board_id else None)
    except (stockfw.StockError, UsageError):
        return pick_board(board_id, "an unknown stock file")
    board = boards.get(prof["board"])
    if board_id and boards.get(board_id).id != board.id:
        want = boards.get(board_id)
        raise UsageError("%s is %s firmware, and the %s can take neither its codec (%s) nor its bootloader key. Give "
                         "%s, or save its key once with `rfoundry key --save` while the radio runs RadioFoundry and "
                         "leave --stock off: refusing"
                         % (prof["name"], stock_radio(prof), want.name, prof["codec_profile"], stock_brief(want)))
    return board


# ---------------------------------------------------------------------------------------------------------------
# inputs: image + manifest, key, stock file

def load_image(args, board_hint):
    """Returns (board, manifest, application image bytes, merged): merged is (stock profile, codec segments) for an
    image with the codec merged in (rfoundry merge, or a build with the stock file in codecs/), else None."""
    if args.release:
        if args.image:
            raise UsageError("give an image file or --release, not both")
        board = pick_board(board_hint, "--release")
        probe = get_probe(args, log=lambda *a: None) if board.build_options else None
        opts = resolve_options(args, board, probe, need_all=True)
        img_path, man_path = relmod.fetch(board.image_id(opts), args.release, args.repo, log=say)
    elif args.image:
        img_path = args.image
        man_path = args.manifest or os.path.splitext(img_path)[0] + ".json"
    else:
        raise UsageError("which firmware? Give an image file (with its .json manifest next to it) or --release "
                         "VERSION (or --release latest)")
    with open(os.path.expanduser(img_path), "rb") as f:
        image = f.read()
    if image.startswith(stockfw.MAGIC):
        raise UsageError("%s is an official Baofeng/TYT firmware file, not a RadioFoundry image. Use it with "
                         "--stock to provide the codec" % img_path)
    if os.path.exists(man_path):
        m = mf.load(man_path)
        board = mf.verify(m, image, board_hint)
        say("image    %s: %s %s (git %s), %d bytes, SHA-256 verified against %s"
            % (os.path.basename(img_path), board.name, m.get("version"), m.get("git"), len(image),
               os.path.basename(man_path)))
        return board, m, image, None
    hint = boards.get(board_hint) if board_hint else None
    if hint is not None and hint.family == "serial-loader":
        # a local HR_C7000 build: rfoundry_<board>.bin, or the build's _codec.bin with the codec slot merged in
        app, slot = serialflash.split_slot(hint, image)
        m = mf.for_dev_build(hint, app)
        mf.verify(m, app, hint.id)
        say("image    %s: a local %s build, application %d bytes%s" % (
            os.path.basename(img_path), hint.name, len(app), ", codec slot merged in (%d bytes)" % len(slot)
            if slot else ""))
        return hint, m, app, slot
    try:
        merged = stockfw.split_merged(image)
    except stockfw.StockError as e:
        raise UsageError("%s: %s" % (img_path, e))
    if merged:
        app, prof, codec = merged
        board = boards.get(prof["board"])
        if board_hint and boards.get(board_hint).id != board.id:
            raise UsageError("%s holds the %s codec, but --board says %s: refusing"
                             % (img_path, board.name, boards.get(board_hint).name))
        m = mf.for_dev_build(board, app)
        mf.verify(m, app, board.id)
        say("image    %s: a %s image with the codec merged in (%s, every window verified by SHA-256), "
            "application %d bytes" % (os.path.basename(img_path), board.name, prof["codec_profile"], len(app)))
        return board, m, app, (prof, codec)
    if not board_hint:
        raise UsageError("no manifest %s next to the image. Release images come with one; for a local build say "
                         "which radio it is for with --board (%s)" % (man_path, ", ".join(sorted(boards.BOARDS))))
    board = boards.get(board_hint)
    m = mf.for_dev_build(board, image)
    mf.verify(m, image, board.id)
    warn("no manifest: treating %s as a local %s build (nothing to verify it against)" % (img_path, board.name))
    return board, m, image, None


def stock_codec(stock, key, board=None):
    """(profile, segments as the merge writes them) from a stock file (decrypted with key) or from a readout of the
    radio's internal flash while it ran its stock firmware (stub/f4stub.py --progmem FILE; no key needed). board: the
    radio's id, to refuse another radio's stock file by name."""
    if stockfw.is_container(stock):
        try:
            return stockfw.extract(stock, key, board=board)
        except stockfw.StockError as e:
            raise UsageError(str(e))
    if stockfw.no_codec(stock):
        raise UsageError(stockfw.no_codec(stock))
    got = stockfw.from_flash(stock)
    if got is None:
        raise UsageError("neither a supported stock firmware file nor a flash readout (from 0x%08X) that holds a "
                         "supported codec; supported: %s" % (stockfw.FLASH_BASE, stock_hint()))
    return got


def load_stock(args):
    if not args.stock:
        return None
    if args.simulate and args.stock == "synthetic":
        return "synthetic"
    with open(os.path.expanduser(args.stock), "rb") as f:
        return f.read()


def get_key(args, board, stock, sim_key=None):
    """The bootloader key: --key FILE, else derived from the stock file, else the saved key, else read from the radio
    if it runs RadioFoundry."""
    if sim_key is not None:
        return sim_key
    if args.key:
        return dfumod.load_key(args.key, board)
    prof = None
    if isinstance(stock, bytes):
        sha = stockfw.sha256(stock)
        prof = stockfw.PROFILES.get(stockfw.profile_key(sha, board.id)) or stockfw.PROFILES.get(sha)
    if prof is not None and stockfw.codec_only(prof):
        # another radio's file that gives this radio's codec: the key comes from elsewhere
        say("key      %s" % stockfw.codec_only(prof))
    elif isinstance(stock, bytes) and stockfw.is_container(stock):
        # another radio's file is refused by name: deriving this radio's key from it could only fail as "could not
        # derive the key"
        if prof is not None and prof["board"] != board.id:
            raise UsageError("%s is a firmware file for the %s, not the %s"
                             % (prof["name"], boards.get(prof["board"]).name, board.name))
        say("key      deriving the %s bootloader key from the stock file" % board.name)
        try:
            return dfumod.check_key(stockfw.derive_key(stock, board.key_sha256), board)
        except stockfw.StockError as e:
            raise UsageError(str(e))
    saved = state.key_path(board.id)
    if os.path.exists(saved):
        say("key      %s" % saved)
        return dfumod.load_key(saved, board)
    if not args.simulate:
        key = bootkey.from_radio(board, args.port)
        if key:
            say("key      read from the radio's bootloader (RadioFoundry, debug link)")
            return dfumod.check_key(key, board)
    raise UsageError("the %s bootloader needs its 1024-byte key. Start the radio with RadioFoundry and connect it (rfoundry reads "
                     "the key from it), or give --stock with %s (rfoundry derives the key from it), or --key FILE, or "
                     "save it once with: rfoundry key --stock FILE --save"
                     % (board.name, stock_hint(board, key=True)))


class Saved(tuple):
    """A codec copy for this install, (profile, segments) with where it came from: origin "radio" (read back from the
    connected radio now) or "saved" (a copy saved on this computer earlier), path (the file it is saved in) and uid
    (the chip UID of the radio it came from, None when unknown)."""

    def __new__(cls, prof, parts, origin, path=None, uid=None):
        t = tuple.__new__(cls, (prof, parts))
        t.origin, t.path, t.uid = origin, path, uid
        return t


def get_saved_codec(args, board, probe, move=False):
    """The codec read back from the radio, or the copy saved from it earlier (codecsave.py), as a Saved, or None. A
    radio running RadioFoundry with this codec hands over a copy: before every update where an update erases it, once
    on the other boards. A radio whose codec is where an earlier release put it (board.codec_former) is always read
    first, before anything is erased: this release's application uses that flash, and the copy is what the codec is
    written from where it goes now. A copy saved earlier is used only where the radio can't be read: an update that
    stopped halfway, a radio back on stock firmware or in its bootloader. Where the probe gives the radio's chip UID,
    only a copy saved from that radio is used for a move (codecsave.find). move: the codec moves for another reason
    (the stub route found a window in the application's flash), handled as a former layout. The copy is never
    deleted."""
    codec = probe.get("codec") if probe else None
    uid = probe.get("uid") if probe else None
    live = bool(probe) and "age_s" not in probe		# answered now, not remembered (state.recent_probe)
    current = bool(probe) and board.codec_present(codec)
    former = move or (codec is not None and codec in board.codec_former)
    saved = codecsave.find(board, uid=uid, strict=former)
    if (current or former) and live and not args.no_probe and (former or not board.keep_codec_supported or saved is None):
        say("codec    reading it back from the radio over the debug link (a read, nothing is written to the radio); "
            "this can take a few minutes")
        progress, finish = _read_progress()
        try:
            got = codecsave.from_radio(board, args.port or probe.get("port"), progress=progress, uid=uid)
        finally:
            finish()
        if got:
            try:
                p = codecsave.save(board, got[1], uid=uid)
                kept = codecsave.find(board, uid=uid, strict=True) if former else True
            except OSError as e:
                p, kept = None, False
                warn("the codec copy could not be saved on this computer: %s" % e)
            if former and (not kept or (kept.prof, kept.parts) != tuple(got)):
                # a move cut short is finished from this copy: one that isn't on disk, intact, can't be used for it
                raise UsageError("the codec was read back from the radio, but the copy could not be saved on this "
                                 "computer (%s), and a move that stops halfway is finished from it: nothing was "
                                 "written. Free the folder, or flash with --stock FILE (%s)"
                                 % (p or codecsave.path(board, uid=uid), stock_hint(board)))
            say("codec    read back from the radio (debug link) and checked; saved in %s" % p)
            return Saved(got[0], got[1], "radio", p, uid)
        if former:
            warn("the codec could not be read back from the radio (codec=%s)" % codec)
    if saved is None:
        if former and uid and codecsave.copies(board):
            warn("the codec copies saved on this computer are from another radio (or from an earlier rfoundry, which "
                 "didn't note the radio): not used for this one")
        return None
    if not (current and board.keep_codec_supported):
        whose = ("saved from this radio" if uid and saved.uid == uid else
                 "saved by an earlier rfoundry, which didn't note the radio" if saved.uid is None else
                 "saved from the radio with chip UID %s" % saved.uid)
        say("codec    the copy %s, checked: %s" % (whose, saved.path))
    return Saved(saved.prof, saved.parts, "saved", saved.path, saved.uid)


def codec_from_source(args, board, d, saved, stock, merged=None, sim_key=None):
    """(profile, segments as the merge writes them) for a merge decision d: from the codec read back or saved (d.source
    "saved"), else from the stock file (--stock), else from the codec merged into the image. A stock file is checked
    to give this board's codec, and says how it was checked. Used by both routes. Returns (profile, segments, key):
    key is the bootloader key when a stock container had to be decrypted, else None"""
    if d.source == "saved":
        return saved[0], codecsave.segments(saved[0], saved[1]), None
    if stock is None and merged:
        return merged[0], merged[1], None
    key = None
    if stock == "synthetic":
        stock_bytes, profiles, _, _ = stockfw.build_synthetic_stock(sim_key, random.Random(7),
                                                                    stockfw.profile_for_board(board.id))
        prof, csegs = stockfw.extract(stock_bytes, sim_key, profiles)
        return prof, stockfw.codec_segments(prof, csegs), None
    if stockfw.is_container(stock):
        key = get_key(args, board, stock, sim_key)
    prof, csegs = stock_codec(stock, key, board.id)
    if prof["board"] != board.id or prof["codec_profile"] != board.codec.id:
        raise UsageError("the stock file holds the %s codec %s, the image expects the %s codec %s"
                         % (prof["board"], prof["codec_profile"], board.id, board.codec.id))
    if stockfw.is_container(stock):
        say("stock    %s verified (SHA-256), codec windows decrypted and checked" % prof["name"])
    else:
        say("stock    a flash readout of a radio with %s: codec windows found and checked (SHA-256)"
            % stockfw.layout_name(prof))
    return prof, stockfw.codec_segments(prof, csegs), key


# ---------------------------------------------------------------------------------------------------------------
# the codec decision

class Decision:
    def __init__(self, mode, why, risk=None, expect_codec=True, source="stock", moves=False):
        self.mode = mode
        self.why = why
        self.risk = risk
        self.expect_codec = expect_codec
        self.source = source		# a merge's codec: "stock" (the stock file) or "saved" (read back from the radio)
        self.moves = moves		# a merge that moves the codec out of a former layout (board.codec_former)


def decide_codec(board, manifest, requested, have_stock, probe, stock_installed, ask=None, have_saved=False,
                 runs_stock=False):
    """Pick keep or merge (docs/dev/release.md "Codec handling"). probe: a debug-link probe of the radio (this run or
    remembered), or None. stock_installed: what the user says the radio runs ("V02.06 CSV"), or None. runs_stock: the
    radio runs its stock firmware, version known or not (implied by stock_installed; the web flasher's "Original
    firmware" without a version). ask: a yes/no
    callable for the interactive question, or None (non-interactive). have_saved: the codec read back from this radio
    (codecsave.py), used where an update can't keep it or the radio's codec can't be checked, before the stock file.
    Raises UsageError when neither is safe."""
    profile = (manifest.get("codec") or {}).get("profile") or board.codec.id
    merge_hint = "flash with --stock FILE to write the codec from your stock firmware (%s)" % stock_hint(board)
    if requested == planmod.MERGE:
        if not have_stock:
            raise UsageError("--codec merge needs --stock: " + stock_hint(board))
        return Decision(planmod.MERGE, "asked for: the codec is written from your stock file")
    if not board.keep_codec_supported:
        if have_saved:
            return Decision(planmod.MERGE, "on the %s, RadioFoundry's firmware shares a flash sector with the codec, so every "
                            "update erases part of it; the copy read back from the radio is written again"
                            % board.name, source="saved")
        if have_stock:
            return Decision(planmod.MERGE, "on the %s, RadioFoundry's firmware shares a flash sector with the codec, so every "
                            "update erases part of it; it is written again from your stock file" % board.name)
        raise UsageError("on the %s, RadioFoundry's firmware shares a flash sector with the codec, so every update erases part "
                         "of it; start the radio with RadioFoundry and connect it (rfoundry reads the codec back and saves a "
                         "copy), or %s" % (board.name, merge_hint))
    if probe:
        pb = boards.from_debuglink_name(probe.get("board") or "")
        if pb is None or pb.id != board.id:
            raise UsageError("the radio reported board %r over its debug link, but this image is for the %s: refusing"
                             % (probe.get("board"), board.name))
        codec = probe.get("codec")
        if codec == profile or board.codec_present(codec):
            return Decision(planmod.KEEP, "RadioFoundry on the radio checked its codec (%s: where it is and every window's CRC) "
                            "and the codec sectors are left alone" % codec)
        if codec in board.codec_former and requested != planmod.KEEP:
            # the codec is where an earlier release put it, partly in flash this release's application uses: it moves.
            # The copy was read back and saved before this (get_saved_codec), so an install that stops at any step
            # is finished by running it again
            moved = ("the radio's codec is where earlier releases kept it (%s), in flash this release's firmware "
                     "uses, so it moves to where this release keeps it" % codec)
            if have_saved:
                return Decision(planmod.MERGE, moved + ": written from the codec copy",
                                source="saved", moves=True)
            if have_stock:
                return Decision(planmod.MERGE, moved + ": written from your stock file", moves=True)
            raise UsageError(moved + ", and it could not be read back from the radio: nothing was written. Start the "
                             "radio with RadioFoundry and connect it (rfoundry reads the codec back and saves a copy), "
                             "or %s" % merge_hint)
        if codec is None:
            what = "firmware too old to report its codec"
        else:
            what = "codec=%s" % codec
        if have_saved and requested != planmod.KEEP:
            return Decision(planmod.MERGE, "the radio has no codec to keep (%s), so the copy saved from it earlier is "
                            "written" % what, source="saved")
        if have_stock and requested != planmod.KEEP:
            return Decision(planmod.MERGE, "the radio has no codec to keep (%s), so it is written from your stock "
                            "file" % what)
        if requested == planmod.KEEP:
            return Decision(planmod.KEEP, "asked for, although the radio reported %s" % what,
                            risk="DMR voice will stay off (FM works) until you flash with --stock", expect_codec=False)
        raise UsageError("the radio reported %s: there is no matching codec in it to keep; %s" % (what, merge_hint))
    if have_saved and requested != planmod.KEEP:
        return Decision(planmod.MERGE, "the radio's codec can't be checked, so the copy saved from it earlier is "
                        "written", source="saved")
    if (runs_stock or stock_installed) and requested == planmod.KEEP and not board.codec.installed:
        # no stock version holds the codec where RadioFoundry keeps it: keeping it means keeping none
        return Decision(planmod.KEEP, "asked for, although no stock firmware of the %s holds the codec where "
                        "RadioFoundry keeps it" % board.name,
                        risk="DMR voice will stay off (FM works) until you flash with --stock", expect_codec=False)
    if stock_installed:
        norm = stock_installed.upper().replace("-", " ").replace("_", " ")
        if any(norm == v.upper() for v in board.codec.installed):
            return Decision(planmod.KEEP, "you said the radio runs stock %s, which holds this codec at the right "
                            "addresses" % stock_installed,
                            risk="if the radio runs anything else, DMR voice stays off (FM works); the firmware checks "
                                 "the codec before it uses it, and flashing again with --stock fixes it")
        if have_stock:
            return Decision(planmod.MERGE, "stock %s keeps its codec at other addresses, so it is written from your "
                            "stock file" % stock_installed)
        if not board.codec.installed:
            raise UsageError("no stock firmware leaves the codec where RadioFoundry keeps it on the %s (stock %s holds its code "
                             "in flash RadioFoundry's application uses); %s" % (board.name, stock_installed, merge_hint))
        raise UsageError("stock %s keeps its codec at other addresses than %s; %s"
                         % (stock_installed, ", ".join(board.codec.installed), merge_hint))
    if have_stock and requested != planmod.KEEP:
        return Decision(planmod.MERGE, "the radio's codec is unknown, so it is written from your stock file")
    risk = ("if the radio doesn't hold that codec, DMR voice stays off (FM works) until you flash again with --stock; "
            "the firmware checks the codec before using it, so nothing worse happens")
    if requested == planmod.KEEP:
        return Decision(planmod.KEEP, "asked for; the radio's codec could not be checked", risk=risk)
    if ask is not None and board.codec.installed:
        say("")
        say("rfoundry can keep the codec that is already in the radio instead of writing one, if the radio holds")
        say("the right one: it is running Baofeng's stock firmware %s, or RadioFoundry with working DMR voice."
            % " or ".join(board.codec.installed))
        say("(Start the radio normally with RadioFoundry and run 'rfoundry probe' first to have it checked instead.)")
        if ask("Is the radio running stock %s (or RadioFoundry with DMR voice working)?" % " or ".join(board.codec.installed)):
            return Decision(planmod.KEEP, "you confirmed the radio holds the codec", risk=risk)
    if not board.codec.installed:	# no stock firmware holds it where RadioFoundry does: only RadioFoundry's own check can tell
        raise UsageError("rfoundry can't tell whether the radio holds the codec where this firmware keeps it. Either "
                         "start the radio with RadioFoundry and run 'rfoundry probe' first, or %s" % merge_hint)
    raise UsageError("rfoundry can't tell whether the radio holds the codec. Either start the radio with RadioFoundry and run "
                     "'rfoundry probe' first, or say --stock-installed \"%s\" if it runs that stock firmware, or %s"
                     % (board.codec.installed[0], merge_hint))


# ---------------------------------------------------------------------------------------------------------------
# radio discovery

def get_probe(args, log=say):
    """A probe of the running radio: now over the debug link, else a recent remembered one."""
    if args.no_probe:
        return None
    p = debuglink.probe(args.port)
    if p:
        state.remember_probe(p)
        log("radio    RadioFoundry running on %s: board %s, git %s, codec %s" % (p["port"], p["board"], p["git"], p["codec"]))
        return p
    p = state.recent_probe()
    if p:
        log("radio    remembered from %d min ago: board %s, git %s, codec %s (rfoundry probe refreshes it)"
            % (p["age_s"] // 60, p.get("board"), p.get("git"), p.get("codec")))
    return p


def _usb_where(dev):
    return (getattr(dev, "bus", None), getattr(dev, "address", None))


def wait_for_dfu(usb, board, wait_s, log=say, gone=None, inform=None):
    """The bootloader's device. gone: a device with the same USB IDs that is not the bootloader (the original firmware
    running normally, learn_original_version): it is passed over until the radio comes back as another device.

    inform: called as inform(board, steps, wait_s) before the wait starts, when the radio is not there yet. The window
    shows it as a dialog with one OK button, so the user reads the key combination and answers before the countdown uses
    its wait up on a radio that is still switched off. None means only the log lines below, as the CLI always had."""
    def find():
        return [d for d in dfumod.find(usb, board) if gone is None or _usb_where(d) != _usb_where(gone)]
    devs = find()
    if not devs and wait_s > 0:
        steps = bootloader_steps(board)
        if inform is not None:
            # (the radio, its steps, the wait): the window words this in Chinese for a board it knows, and falls back to
            # these lines when it does not. It is not a sentence yet for exactly that reason.
            inform(board, steps, wait_s)
        log("")
        log("Put the %s in its bootloader now: %s" % (board.name, steps))
        log("Waiting up to %d s..." % wait_s)
        end = time.monotonic() + wait_s
        while not devs and time.monotonic() < end:
            time.sleep(0.5)
            devs = find()
    if not devs:
        win = "\n" + dfumod.WINDOWS_DRIVER_STEPS if sys.platform == "win32" else ""
        raise UsageError("no radio bootloader found (USB %04X:%04X). Check that the cable carries data and that the "
                         "radio is in its bootloader: %s%s" % (board.dfu_ids + (bootloader_steps(board), win)))
    if len(devs) > 1:
        raise UsageError("%d bootloaders found; connect only one radio" % len(devs))
    return devs[0]


def learn_original_version(args, usb, board, log=say, ask=None, sleep=time.sleep):
    """A board with [flash.original_version]: before the bootloader, read the version the radio's original firmware
    reports (origversion.py) and the hardware option choice it settles. Returns {"version", "choice", "dev"} (choice None
    for a version the board doesn't list; dev: the device that answered, which isn't the bootloader), or None: nothing
    declared, skipped, or no version (a radio already in its bootloader, say), which the radio settles itself."""
    spec = board.original_version
    if not spec or getattr(args, "no_version_read", False):
        return None
    what = spec["hwopt"].lower()
    devs = dfumod.find(usb, board)
    if not devs and ask and ask("Read the radio's firmware version first, so RadioFoundry knows its %s? Connect the "
                                "radio switched on normally (not in its bootloader)" % what, default=True):
        log("Waiting up to %d s for the radio..." % args.wait)
        end = time.monotonic() + args.wait
        while not devs and time.monotonic() < end:
            sleep(0.5)
            devs = dfumod.find(usb, board)
    if len(devs) != 1:
        return None
    dev = devs[0]
    try:
        fp = dfumod.fingerprint(usb, dev)
    except dfumod.DfuError as e:
        log("version  not read: %s" % str(e).splitlines()[0])
        return None
    # the strings tell the original firmware from the bootloader before anything is sent
    if not origversion.runs_original(spec, fp["interfaces"]):
        log("version  the radio is not running its original firmware (in its bootloader already?): the %s is not "
            "read from here" % what)
        return None
    try:
        intf = dfumod.open_device(usb, dev)
    except dfumod.DfuError as e:
        log("version  not read: %s" % str(e).splitlines()[0])
        return None
    try:
        kind, v = origversion.read_dfu_info(dev, intf, log=lambda m: log("         " + m))
    finally:
        dfumod.release(usb, dev)
    if kind == origversion.BOOTLOADER:
        log("version  the radio is in its bootloader already: the %s is not read from here" % what)
        return None
    if v is None:
        log("version  no original firmware version from the radio")
        return None
    choice = origversion.choice_for(spec, v)
    if choice is None:
        log("version  original firmware %s: not a version rfoundry knows the %s of; the radio settles it itself"
            % (v, what))
    else:
        log("version  original firmware %s: %s %s (stored once RadioFoundry runs)" % (v, what, choice))
    return {"version": v, "choice": choice, "dev": dev}


def learned_hint(board, learned):
    """How to set a learned choice by hand, when rfoundry couldn't store it."""
    return ("set %s to %s on the radio: Settings > Advanced > Hardware" % (board.original_version["hwopt"],
                                                                            learned["choice"]))


def store_learned(port, board, learned, log=say, link_fn=None):
    """After RadioFoundry's first start: store the choice the original firmware's version settled, unless the radio
    already holds one. A different stored choice is reported and kept: a person set it."""
    if not learned or not learned.get("choice"):
        return
    name, choice = board.original_version["hwopt"], learned["choice"]
    try:
        link = (link_fn or debuglink.Link)(port)
    except Exception as e:
        warn("could not open %s to store the %s (%s): %s" % (port, name.lower(), e, learned_hint(board, learned)))
        return
    try:
        opts = link.hwopts()
        action, i, c, held = origversion.hwopt_action(opts, name, choice)
        if action == "store":
            link.hwopt_set(i, c)
            # the radio says whether a restart is still due (none when it already runs that choice)
            restart = link.hwopts()[i].get("state") == "restart"
            log("stored   %s %s, from original firmware %s%s" % (name.lower(), choice, learned["version"],
                "; it applies from the next start: switch the radio off and on" if restart else ""))
        elif action == "same":
            log("ok       the radio already holds %s %s" % (name.lower(), choice))
        elif action == "mismatch":
            warn("the radio holds %s %s, but its original firmware %s says %s. Left as it is: if %s is wrong, change "
                 "it on the radio (Settings > Advanced > Hardware)" % (name.lower(), held, learned["version"], choice,
                                                                     held))
        else:
            log("note     this RadioFoundry build has no %s %s: nothing stored" % (name.lower(), choice))
    except (debuglink.LinkError, OSError) as e:
        warn("could not store the %s (%s): %s" % (name.lower(), e, learned_hint(board, learned)))
    finally:
        link.close()


def ask_choice(name, choices, versions):
    """On a terminal: which choice of the hardware option `name` (an index), or None."""
    if not sys.stdin.isatty():
        return None
    say("")
    for i, c in enumerate(choices):
        say("  %d  %s%s" % (i + 1, c, ("   (original firmware %s)" % ", ".join(m + ".xx" for m in versions[i]))
                                     if versions[i] else ""))
    while True:
        try:
            a = input("%s (1-%d, Enter to set it on the radio later): " % (name, len(choices))).strip()
        except EOFError:
            return None
        if not a:
            return None
        if a.isdigit() and 1 <= int(a) <= len(choices):
            return int(a) - 1


def hwopt_prompt(port, board, log=say, choose=ask_choice, link_fn=None):
    """After the install: a hardware option the radio still needs from a person (it can't detect it and the install
    didn't learn it) is asked for on a terminal, else said plainly with where to set it on the radio. A restart still
    due is said too. The radio won't transmit until either is done."""
    try:
        link = (link_fn or debuglink.Link)(port)
    except Exception:
        return
    try:
        p = origversion.pending_hwopt(link.hwopts())
        if p is None:
            return
        i, o = p
        if o["state"] == "restart":
            warn("switch the radio off and on: its %s applies from the next start. It won't transmit until then"
                 % o["name"].lower())
            return
        spec = board.original_version if board.original_version and board.original_version.get("hwopt") == o["name"] \
            else None
        warn("the radio can't detect its %s and won't transmit until it knows it (receiving works). Not sure? Pick "
             "the first; if the radio then hears nothing on a channel it should hear, pick another" % o["name"].lower())
        while True:
            c = choose(o["name"], o["choices"], [origversion.majors_for(spec, x) for x in o["choices"]])
            if c is None:
                warn("set it on the radio: Settings > Advanced > Hardware > %s. The home screen reminds you until "
                     "then" % o["name"])
                return
            try:
                link.hwopt_set(i, c)
            except debuglink.LinkError as e:
                warn("the radio refused %s %s (%s): it doesn't match what the radio found on its board. Pick another"
                     % (o["name"].lower(), o["choices"][c], e))
                continue
            if link.hwopts()[i].get("state") == "restart":
                log("stored   %s %s: switch the radio off and on, it applies from the next start"
                    % (o["name"].lower(), o["choices"][c]))
            else:
                log("stored   %s %s: the radio is ready to transmit" % (o["name"].lower(), o["choices"][c]))
            return
    except (debuglink.LinkError, OSError) as e:
        warn("could not read the radio's hardware options (%s): check Settings > Advanced > Hardware on the radio" % e)
    finally:
        link.close()


def check_bootloader(usb, dev, board, log=say):
    fp = dfumod.fingerprint(usb, dev)
    log("found    bootloader: %r, product %r, serial %r" % (fp["string1"], fp["product"], fp["serial"]))
    for i in fp["interfaces"]:
        log("         layout %r" % i)
    if board.dfu_string1 and board.dfu_string1.split()[0] not in (fp["string1"] or ""):
        raise UsageError("this is not the radio's own bootloader (string 1 is %r, expected %r). ST's ROM bootloader "
                         "would write the encrypted image as is: refusing" % (fp["string1"], board.dfu_string1))
    if board.original_version and origversion.runs_original(board.original_version, fp["interfaces"]):
        raise UsageError("the radio is running its original firmware, not its bootloader (the same USB IDs): put it "
                         "in its bootloader (%s) and run the same command" % bootloader_steps(board))
    if dfumod.normal_mode(fp["interfaces"], board):
        raise UsageError("the radio is switched on normally, not in its bootloader (its layout reads %r). Writing "
                         "through it could erase the bootloader: refusing. Switch it off, put it in its bootloader "
                         "(%s) and try again" % (fp["interfaces"][0], bootloader_steps(board)))
    return fp


# ---------------------------------------------------------------------------------------------------------------
# commands

def cmd_flash(args):
    sim = args.simulate
    probe = None
    sim_key = None
    if sim:
        say("SIMULATION: a fake radio in state %r, nothing is sent to any device" % sim)
        from . import fakedfu
        sim_key = fakedfu.synthetic_key()
    board, man, image, merged = load_image(args, args.board)
    if board.family == "serial-loader":
        return cmd_flash_serial(args, board, man, image, merged)
    if board.family == "serial-iap":
        raise UsageError("%s is installed with the web flasher or stub/stubtool.py, not with rfoundry" % board.name)
    if args.route == serialflash.STUB:
        return cmd_flash_stub(args, board, image, merged)
    if args.route != serialflash.AUTO:
        raise UsageError("--route is for the radios flashed over a programming cable (DM-1801 Pro, DM-32UV) and "
                         "--route stub (radios running RadioFoundry with stub entry)")
    stock = load_stock(args)
    if isinstance(stock, bytes):
        check_stock_for_board(stock, board)
    if merged and stock is not None:
        say("stock    the image carries the codec, so the stock file only gives the bootloader key")

    # the codec: what the radio says, what the user says
    if sim:
        name = board.debuglink_names[0]
        probe = {"rfoundry-codec": {"board": name, "git": "00000000", "codec": board.codec.id, "port": "sim"},
                 "rfoundry-nocodec": {"board": name, "git": "00000000", "codec": "absent", "port": "sim"}}.get(sim)
        if probe:
            say("radio    (simulated) RadioFoundry running: codec %s" % probe["codec"])
    else:
        probe = get_probe(args)
    if probe and not args.board:
        pb = boards.from_debuglink_name(probe.get("board") or "")
        if pb and pb.id != board.id:
            raise UsageError("the radio is a %s, the image is for the %s: refusing" % (pb.name, board.name))
    check_options(board, man, resolve_options(args, board, probe))
    interactive = None if (args.yes or args.dry_run) else ask_yes
    # The window replaces this with a dialog that has one OK button; a terminal prints the lines, as it always has
    notice = None if (args.yes or args.dry_run) else inform
    saved = None
    if not merged and not sim:
        saved = get_saved_codec(args, board, probe)
    if merged and args.codec != planmod.KEEP:
        d = Decision(planmod.MERGE, "the image carries the codec (%s), so it is written from the image"
                     % merged[0]["codec_profile"],
                     moves=bool(probe) and probe.get("codec") in board.codec_former)
    else:
        d = decide_codec(board, man, args.codec, stock is not None, probe, args.stock_installed, interactive,
                         have_saved=saved is not None)
    say("codec    %s: %s" % (d.mode.upper(), d.why))
    if d.risk:
        warn(d.risk)

    codec_segs = []
    codec_prof = None	# the stock profile whose layout the merge writes
    key = None
    if d.mode == planmod.MERGE:
        codec_prof, codec_segs, key = codec_from_source(args, board, d, saved, None if merged else stock, merged,
                                                        sim_key)

    p = planmod.make_plan(board, mf.segments(man, image), d.mode, codec_segs,
                          board.merge_windows(codec_prof) if codec_segs else None, vector_last=d.moves)
    say("")
    say("plan:")
    for line in p.describe():
        say("  " + line)
    say("")
    if args.dry_run:
        say("dry run: nothing was erased or written")
        return 0

    if key is None:
        key = get_key(args, board, stock if isinstance(stock, bytes) else None, sim_key)
    if board.family != "usb-dfu":
        raise UsageError("flashing the %s isn't supported by rfoundry yet" % board.name)

    learned = None
    if sim:
        if sim == "stock":	# the original firmware answers the version read before the radio enters its bootloader
            learned = learn_original_version(args, fakedfu.FakeUsb([fakedfu.FakeOriginalFirmware(board)]), board)
        flash = fakedfu.stock_flash(board, random.Random(3), [] if sim == "blank" else
                                    [(a, stockfw.random_bytes(random.Random(a), n))
                                     for a, n in board.codec.windows])
        dev = fakedfu.FakeUsbDevice(board, key, flash)
        usb = fakedfu.FakeUsb([dev])
        before = bytes(dev.flash)
    else:
        usb = dfumod.import_usb()
        # a radio already running RadioFoundry has no original firmware to ask
        if not probe:
            learned = learn_original_version(args, usb, board, ask=interactive)
        # The window answers this one; --yes and --dry-run runs (interactive None) only log it, as before
        dev = wait_for_dfu(usb, board, args.wait, gone=learned["dev"] if learned else None, inform=notice)
    check_bootloader(usb, dev, board)
    if not args.yes and not sim and not ask_yes("Erase and write %d sector(s) now?" % len(p.erase), default=True):
        say("nothing done")
        return 1
    intf = dfumod.open_device(usb, dev)
    started = None if sim else flash_started(args, board, man)

    tty = sys.stdout.isatty()

    def progress(done, total):
        pct = done * 100 // total
        if tty:
            sys.stdout.write("\rwriting  %d/%d blocks (%d%%)" % (done, total, pct))
            if done == total:
                sys.stdout.write("\n")
        elif done == total or pct // 25 != (done - 1) * 100 // total // 25:
            sys.stdout.write("writing  %d/%d blocks (%d%%)\n" % (done, total, pct))
        sys.stdout.flush()

    try:
        dfumod.Dfu(dev, intf, log=lambda m: say("         " + m), sleep=(lambda s: None) if sim else time.sleep) \
            .run(p, key, progress)
    except BaseException as e:
        flash_finished(started, e)
        if isinstance(e, dfumod.DfuError) or not isinstance(e, Exception):
            raise
        raise dfumod.DfuError("USB error while flashing: %s. The bootloader is never erased: put the radio in its "
                              "bootloader again (%s) and run the same command" % (e, bootloader_steps(board)))
    finally:
        dfumod.release(usb, dev)
    flash_finished(started)
    if not sim:
        state.forget_probe()
    say("done     the radio restarts into RadioFoundry %s" % man.get("version"))

    if sim:
        if learned and learned["choice"]:
            say("radio    (simulated) after the first start rfoundry stores %s %s over the debug link"
                % (board.original_version["hwopt"].lower(), learned["choice"]))
        return report_simulation(board, p, dev, before, d)
    if args.no_verify:
        if learned and learned["choice"]:
            say("note     " + learned_hint(board, learned))
        if _was_stock_install(args, probe):
            _migrate_stock_codeplug(board, args)
        return 0
    rc = verify_after(args, board, man, d, learned=learned)
    if rc == 0 and _was_stock_install(args, probe):
        _migrate_stock_codeplug(board, args)
    return rc


def _progress(unit):
    tty = sys.stdout.isatty()

    def progress(done, total):
        if not total:
            return
        pct = done * 100 // total
        if tty:
            sys.stdout.write("\rwriting  %d/%d %s (%d%%)" % (done, total, unit, pct))
            if done == total:
                sys.stdout.write("\n")
        elif done == total or pct // 25 != (done - 1) * 100 // total // 25:
            sys.stdout.write("writing  %d/%d %s (%d%%)\n" % (done, total, unit, pct))
        sys.stdout.flush()
    return progress


def _in_app(board, windows):
    """The windows (addr, length) that lie in the application's flash"""
    lo, hi = board.app_region
    return [(a, n) for a, n in windows or () if a < hi and a + n > lo]


def stub_codec_move(args, board, image, merged=None):
    """(image, source) for the stub route: the image as it is and source None, unless the radio's codec lies in flash
    this build uses: it is where an earlier release put it (board.codec_former), or the descriptor in the radio's flash
    names a window in the application's flash. Then the codec is merged into the image, so the stub writes it where it
    goes now in the same install, and source says where it came from: a Saved (read back now, or saved earlier) or
    "stock" (--stock) or "image" (the codec merged into the image). The stub erases sector 3 first: a radio that stops
    halfway starts in its bootloader, and the bootloader route finishes the move from the same source. Everything is
    checked before the radio is handed to the stub: a move with no source, or with --codec keep, is refused there and
    nothing on the radio changes."""
    if not board.codec_former:
        return image, None
    probe = get_probe(args)
    codec = probe.get("codec") if probe else None
    former = codec in board.codec_former
    live = bool(probe) and "age_s" not in probe
    stray = []
    if live and not former and not board.codec_present(codec):
        wins = codecsave.descriptor_windows(args.port or probe.get("port"))
        if wins is None:
            say("codec    the codec descriptor could not be read; the stub checks it again before it erases anything")
        stray = _in_app(board, wins)
    if not (former or stray):
        return image, None
    where = ("is where earlier releases kept it (%s)" % codec if former else
             "has a window in flash this build uses (0x%08X, the descriptor in the radio's flash says so)" % stray[0][0])
    if args.codec == planmod.KEEP:
        raise UsageError("the radio's codec %s, so this install has to move it and can't keep it: nothing was written. "
                         "Run it again without --codec keep (rfoundry reads the codec back from the radio first)"
                         % where)
    saved = get_saved_codec(args, board, probe, move=True)
    stock = None if merged else load_stock(args)
    if isinstance(stock, bytes):
        check_stock_for_board(stock, board)
    have_stock = stock is not None or bool(merged)
    if former:
        d = decide_codec(board, {}, args.codec, have_stock, probe, None, None, have_saved=saved is not None)
    elif saved is not None:
        d = Decision(planmod.MERGE, "the radio's codec %s: it moves, written from the codec copy" % where,
                     source="saved", moves=True)
    elif have_stock:
        d = Decision(planmod.MERGE, "the radio's codec %s: it moves, written from %s" % (
            where, "the codec merged into the image" if merged else "your stock file"), moves=True)
    else:
        raise UsageError("the radio's codec %s, and it could not be read back from the radio: nothing was written. "
                         "Start the radio with RadioFoundry and connect it (rfoundry reads the codec back and saves a "
                         "copy), or flash with --stock FILE (%s)" % (where, stock_hint(board)))
    say("codec    %s: %s" % (d.mode.upper(), d.why))
    if d.mode != planmod.MERGE:		# decide_codec merges or raises for a former layout unless asked to keep
        raise UsageError("the radio's codec %s, and this install can't keep it: nothing was written" % where)
    prof, segs, _ = codec_from_source(args, board, d, saved, stock, merged)
    try:
        image = stockfw.merge(image, prof, segs)
    except stockfw.StockError as e:
        raise UsageError(str(e))
    return image, (saved if d.source == "saved" else "image" if stock is None else "stock")


def stub_move_note(source):
    """What finishes a move the stub route started and didn't end, for each codec source"""
    if isinstance(source, Saved):
        return ("run the same install again (through the bootloader route, no --route, if the radio now starts in "
                "its bootloader): the codec copy saved in %s finishes the move" % source.path)
    if source == "stock":
        return ("run the same install again with the same --stock file (through the bootloader route, no --route, if "
                "the radio now starts in its bootloader): the codec is written from it")
    return ("run the same install again with the same image (through the bootloader route, no --route, if the radio now "
            "starts in its bootloader): the codec merged into it finishes the move")


def cmd_flash_stub(args, board, image, merged):
    """A radio with a flash stub route (stubroute.py): RadioFoundry must be running with stub entry."""
    if board.id not in stubroute.BOARDS:
        raise UsageError("the %s has no flash stub; use the bootloader route" % board.name)
    if args.simulate:
        raise UsageError("--simulate does not cover the stub route")
    image, source = stub_codec_move(args, board, image, merged)
    if merged and source is None:
        warn("the codec in this image is ignored: the stub route keeps the radio's own codec")
    if source is None and (args.codec == "merge" or (args.stock and args.codec == "auto")):
        warn("the stub route never writes a codec; --stock is ignored (use the bootloader route to write one)")
    say("route    stub: the radio must be ON and run RadioFoundry built with CONFIG_STUB_ENTRY=y")
    if args.dry_run:
        say("dry run: %d bytes would be written (changed sectors only)" % len(image))
        return 0
    if not args.yes and not ask_yes("Write the changed sectors now?", default=True):
        return 1
    try:
        rc = stubroute.run(board, image, args.port, log=say)
    except stubroute.StubRouteError as e:
        raise UsageError(str(e))
    if rc and source is not None:
        say("note     the codec move may not have finished: " + stub_move_note(source))
    return rc


def _read_progress():
    """(progress, finish) for codecsave.read_codec: one dot for each window read (the read searches the layouts the board has
    and stops at the first that matches, so there is no total), the line ended by finish."""
    dots = []

    def progress():
        sys.stdout.write("." if dots else "reading  .")
        sys.stdout.flush()
        dots.append(1)

    def finish():
        if dots:
            sys.stdout.write("\n")
            sys.stdout.flush()
    return progress, finish


def cmd_flash_serial(args, board, man, app, slot):
    """The HR_C7000 radios over the programming cable (serialflash.py): the stub when the radio runs RadioFoundry with stub
    entry, else Baofeng's update mode."""
    sf = serialflash
    if args.simulate:
        raise UsageError("--simulate runs the DM-1701 bootloader model only")
    if args.key or args.stock_installed:
        raise UsageError("the %s needs no bootloader key and no --stock-installed" % board.name)
    stock = load_stock(args)
    try:
        dev = sf.find_cable(args.port)
    except sf.SerialError as e:
        if not args.dry_run:
            raise
        dev = None
        say("cable    none found (%s)" % e)
    probe = None
    offered = False
    if dev and not args.no_probe and args.route != sf.BOOTLOADER:
        probe = sf.probe(dev)
        if probe:
            pb = boards.from_debuglink_name(probe.get("board") or "")
            if pb is None or pb.id != board.id:
                raise UsageError("the radio on %s reported board %r, the image is for the %s: refusing"
                                 % (dev, probe.get("board"), board.name))
            offered = sf.stub_offered(dev)
            say("radio    RadioFoundry running on %s: board %s, git %s, codec %s, stub entry %s"
                % (dev, probe.get("board"), probe.get("git"), probe.get("codec"), "yes" if offered else "no"))
    route, why = sf.choose_route(args.route, probe, offered)
    say("route    %s: %s" % (route.upper(), why))
    mode, cwhy, risk, expect_codec, source = sf.decide_codec(board, route, args.codec, slot is not None,
                                                             stock is not None, probe)
    if mode == planmod.MERGE and source == "file":
        slot, name = sf.slot_from_file(board, app, stock)
        say("stock    %s verified (SHA-256), codec slot built" % name)
    say("codec    %s: %s" % (mode.upper(), cwhy))
    if risk:
        warn(risk)
    raw = sf.contiguous(board, app, slot if mode == planmod.MERGE else None)

    say("")
    say("plan:")
    for line in sf.describe(board, route, raw, mode):
        say("  " + line)
    say("")
    if args.dry_run:
        say("dry run: nothing was erased or written")
        return 0

    if route == sf.BOOTLOADER:
        for line in sf.update_mode_steps(board):
            say(line)
        if not args.yes:
            if not sys.stdin.isatty():
                raise UsageError("Baofeng's update mode needs you at the radio: run in a terminal, or pass --yes")
            try:
                input("Press Enter when the radio is in update mode (Ctrl-C stops; nothing is written yet) ")
            except EOFError:
                raise UsageError("stopped: nothing was written")
        say("waiting  for the update mode loader on %s (up to %d s)..." % (dev, args.wait))
    elif not args.yes and not ask_yes("Write the changed sectors now?", default=True):
        say("nothing done")
        return 1
    started = flash_started(args, board, man)
    try:
        if route == sf.STUB:
            written, same = sf.flash_stub(dev, raw, log=lambda m: say("         " + m),
                                          progress=_progress("changed sectors"))
            say("done     %d sector(s) written, %d unchanged, every one checked by CRC; the radio restarts into RadioFoundry %s"
                % (written, same, man.get("version")))
        else:
            sf.flash_bootloader(dev, raw, board, log=say, progress=_progress("blocks"), wait_s=args.wait,
                                name=os.path.basename(args.image or "rfoundry.bin"))
            say("done     the radio restarts into RadioFoundry %s" % man.get("version"))
    except BaseException as e:
        flash_finished(started, e)
        raise
    flash_finished(started)
    state.forget_probe()
    if args.no_verify:
        return 0
    return verify_serial(dev, board, man, expect_codec)


def verify_serial(dev, board, man, expect_codec, wait_s=25, probe_fn=None, sleep=time.sleep):
    """After the restart: RadioFoundry's VERSION over the cable, compared with what was flashed."""
    say("checking the radio after the restart (up to %d s; --no-verify skips this)..." % wait_s)
    p = serialflash.wait_for_rfoundry(dev, wait_s, probe_fn, sleep)
    if p is None:
        say("the radio did not answer on its debug link. If its screen shows RadioFoundry, all is well. If it stays dark, "
            "flash again through update mode (--route bootloader).")
        return 0
    want_git = man.get("git")
    got_git = p.get("git") or ""
    if want_git and want_git != "unknown" and not got_git.startswith(want_git):
        if got_git in ("", "unknown"):
            # A warning, not a failure. The image was built in a tree without .git, so its own git string is "unknown"
            # while the manifest names the commit: the sectors were erased, written and read back, and the radio came up
            # and answered, which is a good flash. Reporting it failed told a user with a working radio that it had
            # failed.
            warn("the radio reports git %s because the image was built outside a git checkout; the manifest says %s. "
                 "The flash itself succeeded" % (got_git or "unknown", want_git))
        else:
            # Two real build labels that differ: another build is on the radio, not the one just written. That is what
            # this check is for.
            warn("the radio reports git %s, the image is %s: the radio is not running the build that was just written"
                 % (got_git, want_git))
            return 1
    say("radio    running RadioFoundry git %s, codec %s" % (p.get("git"), p.get("codec")))
    if board.codec_present(p.get("codec")):
        say("ok       DMR voice is ready")
        return 0
    say("note     the radio has no usable codec (codec=%s): FM works, DMR voice is off. Flash again with --stock FILE "
        "(a program flash read of this radio: stubtool.py PORT --progmem FILE)" % p.get("codec"))
    return 0 if not expect_codec else 1


def report_simulation(board, p, dev, before, d):
    ok = True
    erased = [hex(a) for a in dev.erased]
    say("sim      erased %s; %d blocks written; vendor commands %s; exit %s"
        % (", ".join(erased), dev.blocks, dev.vendor, "yes" if dev.exited else "NO"))
    for s in board.codec_sectors():
        same = dev.read(s.addr, s.size) == before[s.addr - 0x08000000:s.end - 0x08000000]
        if d.mode == planmod.KEEP:
            say("sim      codec sector %d %s" % (s.index, "unchanged" if same else "CHANGED"))
            ok = ok and same
    for st in p.writes:
        want = b"".join(b for _, b in st.blocks)
        got = dev.read(st.sector.addr, len(want))
        if got != want:
            say("sim      sector %d content MISMATCH" % st.sector.index)
            ok = False
    if dev.violations:
        say("sim      %d bytes programmed over non-erased flash" % len(dev.violations))
        ok = False
    say("sim      %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def verify_after(args, board, man, d, wait_s=25, learned=None):
    """After the reset: wait for RadioFoundry's debug link and compare its git and codec with what was flashed; store
    what the original firmware's version settled (learned, store_learned)."""
    hint = learned_hint(board, learned) if learned and learned["choice"] else None
    if debuglink.find_ports() is None:
        say("(install pyserial to have rfoundry check the radio after flashing)")
        if hint:
            say("note     " + hint)
        return 0
    say("checking the radio after the restart (up to %d s; --no-verify skips this)..." % wait_s)
    end = time.monotonic() + wait_s
    p = None
    while time.monotonic() < end and p is None:
        time.sleep(1.0)
        p = debuglink.probe(args.port)
    if p is None:
        say("the radio did not answer on its debug link. If its screen shows RadioFoundry, all is well (an FM-only build "
            "without USB has no debug link). If the screen stays dark, flash again from the bootloader.")
        if hint:
            say("note     " + hint)
        return 0
    pb = boards.from_debuglink_name(p.get("board") or "")
    if pb is None or pb.id != board.id:
        # another radio running RadioFoundry answered first (no --port): nothing of it is remembered or changed
        say("the %s answered on %s, not the %s: not checked. Run 'rfoundry probe --port PORT' with the %s's port to "
            "check it" % (p.get("board"), p["port"], board.name, board.name))
        if hint:
            say("note     " + hint)
        return 0
    state.remember_probe(p)
    store_learned(p["port"], board, learned)
    hwopt_prompt(p["port"], board)
    want_git = man.get("git")
    got_git = p.get("git") or ""
    if want_git and want_git != "unknown" and not got_git.startswith(want_git):
        if got_git in ("", "unknown"):
            # A warning, not a failure. The image was built in a tree without .git, so its own git string is "unknown"
            # while the manifest names the commit: the sectors were erased, written and read back, and the radio came up
            # and answered, which is a good flash. Reporting it failed told a user with a working radio that it had
            # failed.
            warn("the radio reports git %s because the image was built outside a git checkout; the manifest says %s. "
                 "The flash itself succeeded" % (got_git or "unknown", want_git))
        else:
            # Two real build labels that differ: another build is on the radio, not the one just written. That is what
            # this check is for.
            warn("the radio reports git %s, the image is %s: the radio is not running the build that was just written"
                 % (got_git, want_git))
            return 1
    say("radio    running RadioFoundry git %s, codec %s" % (p.get("git"), p.get("codec")))
    if board.codec_present(p.get("codec")):
        say("ok       DMR voice is ready")
        return 0
    say("note     the radio has no usable codec (codec=%s): FM works, DMR voice is off. Flash again with --stock "
        "FILE (%s)" % (p.get("codec"), stock_hint(board)))
    return 0 if not d.expect_codec else 1


def cmd_probe(args):
    p = debuglink.probe(args.port, log=say)
    if p is None:
        if debuglink.find_ports() is None:
            raise UsageError("pyserial is not installed (pip install pyserial, or use the rfoundry executable)")
        raise UsageError("no radio running RadioFoundry found on USB (1FC9:0094). Start it normally (not in the bootloader) "
                         "and connect the cable; stock firmware has no debug link")
    state.remember_probe(p)
    b = boards.from_debuglink_name(p.get("board") or "")
    say("radio    %s on %s, RadioFoundry git %s, chip %s" % (p.get("board"), p["port"], p.get("git"), p.get("uid") or "?"))
    say("codec    %s" % p.get("codec"))
    if b and b.codec_present(p.get("codec")):
        say("ok       the codec can be kept: 'rfoundry flash' will leave the codec sectors alone (remembered for "
            "%d min)" % (state.PROBE_MAX_AGE_S // 60))
    elif p.get("codec") is None:
        say("note     this RadioFoundry build doesn't report its codec; flash with --stock once to be sure")
    elif b and p.get("codec") in b.codec_former:
        say("ok       the codec is where earlier releases kept it: 'rfoundry flash' reads it back from the radio and "
            "moves it")
    else:
        say("note     no codec to keep; flash with --stock FILE (%s)" % stock_hint(b))
    return 0


def cmd_log(args):
    """The crash log the radio kept from its last crash (docs/spec/crash-log.md), read over the debug link.

    A radio that reboots writes what happened before it starts again: the kind (fault, stack overflow, out of memory,
    assert, hang, stall), the program counter and the registers. That record is the only evidence of a crash that leaves
    nothing on the screen, so reading it is the first thing to do when a radio restarts on its own.

    --save writes it beside the other rfoundry files, named for the radio and the time, so a report can carry the file
    instead of a screenshot. --raw prints the view's own keys too (the record's flags, its age), for a bug report that
    has to say whether the radio had already restarted since."""
    p = debuglink.probe(args.port, log=say)
    if p is None:
        raise UsageError("no radio running RadioFoundry found on USB (1FC9:0094). Start it normally (not in the "
                         "bootloader) and connect the cable")
    b = boards.from_debuglink_name(p.get("board") or "")
    link = debuglink.Link(p["port"])
    try:
        view = link.view(debuglink.VIEW_CRASH)
    except Exception as e:
        raise UsageError("the radio did not answer with its crash log: %s" % e)
    finally:
        link.close()
    lines = ["%s=%s" % (k, v) for k, v in view.items() if k.startswith("crash.") or args.raw]
    if not lines:
        say("no crash record: the radio has not crashed since this firmware started")
        return 0
    say("radio    %s on %s, RadioFoundry git %s" % (p.get("board"), p["port"], p.get("git")))
    say("")
    for ln in lines:
        say(ln)
    if args.save:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        import json as _json
        path = os.path.join(state.config_dir(), "logs", "crash-%s-%s.txt" % (b.id if b else "radio", stamp))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# RadioFoundry crash log\n")
            f.write("# radio: %s\n# git: %s\n# read: %s\n\n" % (p.get("board"), p.get("git"), stamp))
            f.write("\n".join(lines) + "\n")
        say("")
        say("saved    %s" % path)
    return 0


def cmd_font(args):
    """Burn the CJK glyph bitmaps, or the pinyin tables, into the data flash region the board names.

    The image is what tools/cjkfont.py --out-bin (or tools/pinyin_table.py --out-bin) wrote: the bytes in the order the
    firmware's lookup reads them at CONFIG_CJK_FONT_ADDR (--pinyin: CONFIG_PINYIN_ADDR). The radio must be running
    RadioFoundry with CONFIG_STUB_ENTRY, as for a serial flash: stub/stubtool.py --write-font does the work (it enters
    its monitor, writes only the sectors that differ and verifies them by CRC), and this hands it the address from the
    board's record."""
    b = pick_board(args.board, "font")
    what = "pinyin" if args.pinyin else "font"
    region = b.stub.get(what) if b.stub else None
    if region is None:
        raise UsageError("%s has no %s region (board.toml [flash.stub] %s); nothing to write" % (b.name, what, what))
    lo, hi = region
    try:
        size = os.path.getsize(args.image)
    except OSError as e:
        raise UsageError(str(e))
    block = 0x1000
    if not size or size % block or size > hi - lo:
        raise UsageError("%s is %d bytes: the %s region at 0x%X holds 0x%X bytes in whole 4 KB sectors (%s --out-bin "
                         "writes it)" % (args.image, size, what, lo, hi - lo,
                                         "tools/pinyin_table.py" if args.pinyin else "tools/cjkfont.py"))
    if args.check and size != hi - lo:
        # A comparison has to cover the whole row: a shorter file would call a radio identical whose tail is another
        # build's
        raise UsageError("%s is %d bytes but the %s region holds %d: --check compares the whole row, so give the file "
                         "that was burned there" % (args.image, size, what, hi - lo))
    say("%-8s %s: %d bytes into 0x%06X-0x%06X, %d sectors" % (what, b.name, size, lo, lo + size, size // block))
    # The file's own record says which index it was built for (tools/cjkfont.py writes it beside the blob). A radio
    # whose firmware reports a different index would draw the wrong glyph for a character, so check before writing.
    # A radio that does not answer (off, in its bootloader) is not refused: the stub route asks it again anyway
    if not args.pinyin:
        meta = args.image + ".json"
        if os.path.exists(meta):
            try:
                with open(meta, encoding="utf-8") as fm:
                    want = json.load(fm)
            except (OSError, ValueError) as e:
                raise UsageError("%s: %s" % (meta, e))
            table = None
            link = None
            try:
                link = debuglink.Link(args.port) if args.port else None
                if link is None:
                    p = debuglink.probe(log=None)
                    link = debuglink.Link(p["port"]) if p else None
                if link is not None:
                    table = link.font_table()
            except Exception:
                table = None		# no radio, or one that does not report its table: nothing to compare
            finally:
                # Closed before stubtool opens the same port: Windows gives a COM port to one handle at a time
                if link is not None:
                    link.close()
            if table and table.get("glyphs") != want.get("glyphs"):
                raise UsageError(
                    "the radio's firmware was built for %s characters and %s for %s: they come from one run of "
                    "tools/cjkfont.py, so flash the firmware that matches this font"
                    % (table.get("glyphs"), args.image, want.get("glyphs")))
            if table and table.get("in_flash") and table.get("index_hash") != int(want["index_hash"], 0):
                raise UsageError(
                    "the radio's index hash is 0x%08X and %s was built with %s: flash the firmware that matches it"
                    % (table["index_hash"], args.image, want["index_hash"]))
    return _write_row(b, what, args.image, args.check, args.port, args.dry_run)


def _write_row(b, what, image, check, port, dry_run):
    """Burn image into the board's [flash.stub] row what (font, pinyin, voice), or with check compare it, writing
    nothing, through stub/stubtool.py: the radio running RadioFoundry enters the stub, which writes only the sectors that
    differ and verifies them by CRC."""
    # stub/stubtool.py is not on the import path of an installed rfoundry: serialflash.tool() finds it in a checkout
    # or, in the single-file executable, in the copy bundled there
    stubtool = serialflash.tool("stubtool")
    # The row's address is the board's and the stub tools take it from the same record, so no range is passed here: one
    # number in two places is one that can disagree
    # The radio runs RadioFoundry, not the stub: --rfoundry-enter loads the stub over the debug link first (without it
    # stubtool waits for a stub that never answers, "the stub's USB port did not come back"), and --boot reset starts
    # RadioFoundry again afterwards, so the radio reads the new row without a power cycle
    argv = ["--board", b.id, "--rfoundry-enter"]
    if check:
        # Read the row back and compare, writing nothing: is this file the one the radio has?
        argv += ["--check-font", what, "--write-font", image]
    else:
        argv += ["--font-row", what, "--write-font", image]
    argv += ["--boot", "reset"]
    # stubtool's port is its one positional argument, and without it it stops with "give PORT". The port is looked for
    # here the way every other command finds a running radio: a radio in network mode has no COM port at all
    if not port and not dry_run:
        found = debuglink.probe(log=None)
        if found is None:
            raise UsageError("no radio running RadioFoundry answered, and the %s row is written through it: switch "
                             "the radio on (not in its bootloader), connect the cable, and try again" % what)
        port = found["port"]
    if port:
        argv.insert(0, port)
    if dry_run:
        say("dry run  would run: stubtool.py %s" % " ".join(argv))
        return 0
    return stubtool.main(argv)


VOICE_MAGIC = b"RFVP"
VOICE_VERSION = 1


def voice_pack_problems(data, room):
    """Why data can't be a voice pack for a row of room bytes (docs/spec/voice-prompts.md 3.2): its header, its CRC,
    its index against its length, and the room. Empty when it is one."""
    if len(data) < 24 or data[:4] != VOICE_MAGIC:
        return ["not a voice pack (tools/voicepack.py build writes one)"]
    version, keys = struct.unpack_from("<HH", data, 4)
    if version != VOICE_VERSION:
        return ["format version %d; this rfoundry and the firmware read version %d: rebuild it with this tree's "
                "tools/voicepack.py" % (version, VOICE_VERSION)]
    out = []
    if zlib.crc32(data[24:]) != struct.unpack_from("<I", data, 20)[0]:
        out.append("its CRC doesn't match: the file is damaged or cut short")
    if len(data) < 24 + 8 * keys:
        out.append("its index runs past its end")
    else:
        frames = (len(data) - 24 - 8 * keys) // 11
        for i in range(keys):
            w = struct.unpack_from("<I", data, 24 + 8 * i + 4)[0]
            if (w & 0xFFFFF) + (w >> 20) > frames:
                out.append("entry %d points past the frames" % i)
                break
    if len(data) > room:
        out.append("%d bytes, and the voice row holds %d" % (len(data), room))
    return out


def cmd_voice(args):
    """Burn a voice pack into the board's voice row, or check whether the radio has it.

    The pack is what tools/voicepack.py build wrote. The firmware reads it at the flash map's voice area, so the row is
    the board's (board.toml [flash.stub] voice). The file is padded to the whole row with erased bytes: a shorter pack
    after a longer one leaves none of the old one behind, and a check compares the whole row."""
    b = pick_board(args.board, "voice")
    region = b.stub.get("voice") if b.stub else None
    if region is None:
        raise UsageError("%s has no voice row (board.toml [flash.stub] voice): voice prompts aren't built for it" % b.name)
    lo, hi = region
    try:
        with open(args.pack, "rb") as f:
            data = f.read()
    except OSError as e:
        raise UsageError(str(e))
    bad = voice_pack_problems(data, hi - lo)
    if bad:
        raise UsageError("%s: %s" % (args.pack, "; ".join(bad)))
    lang = data[8:16].rstrip(b"\0").decode("ascii", "replace")
    keys = struct.unpack_from("<H", data, 6)[0]
    say("voice    %s: %s, %s pack, %d keys, %d bytes into 0x%06X-0x%06X" % (b.name, args.pack, lang, keys, len(data),
                                                                          lo, hi))
    with tempfile.TemporaryDirectory() as d:
        image = os.path.join(d, "voice-row.bin")
        with open(image, "wb") as f:
            f.write(data + b"\xff" * (hi - lo - len(data)))
        return _write_row(b, "voice", image, args.check, args.port, args.dry_run)


def cmd_prepare(args):
    """A Chinese build in one go: the font and the pinyin tables checked against the firmware, then the firmware and
    the two blobs written, then the rows read back.

    A Chinese image keeps its glyphs and its pinyin tables in the data flash (CONFIG_CJK_FONT_IN_FLASH,
    CONFIG_PINYIN_IN_FLASH), so flashing only the firmware leaves those rows as they were: a different build's glyphs
    draw the wrong character, and a radio that never had them draws boxes. This runs both halves in the order that
    leaves nothing half-written.
    """
    b = pick_board(args.board, "prepare")
    fonts = []
    for what, path in (("font", args.font), ("pinyin", args.pinyin)):
        if path is None:
            continue
        region = b.stub.get(what) if b.stub else None
        if region is None:
            if what == "font":
                raise UsageError("%s has no font row (board.toml [flash.stub] font)" % b.name)
            warn("%s has no pinyin row; %s not written" % (b.name, path))
            continue
        lo, hi = region
        size = os.path.getsize(path)
        block = 0x1000
        if not size or size % block or size > hi - lo:
            raise UsageError("%s is %d bytes: the %s row holds 0x%X bytes in whole 4 KB sectors"
                             % (path, size, what, hi - lo))
        # The font's own record says which index its bitmaps were built for. The firmware reports the index it looks
        # glyphs up with, and a radio that disagrees draws the wrong character for every one of them. A blob without
        # its record is still written: the row is what the radio lacks, and the warning says the check was skipped.
        # (It used to be dropped from the list instead, so a payload without the .json -- the v26.12.17 window shipped
        # one -- flashed nothing and ended in "nothing to do" once the table check was fixed.)
        if what == "font":
            meta = path + ".json"
            if os.path.exists(meta):
                try:
                    with open(meta, encoding="utf-8") as fm:
                        fonts.append((what, path, json.load(fm)))
                except (OSError, ValueError) as e:
                    raise UsageError("%s: %s" % (meta, e))
            else:
                warn("%s has no .json: its character count and index hash can't be checked against the firmware"
                     % path)
                fonts.append((what, path, None))
        else:
            fonts.append((what, path, None))

    # What the radio's firmware says it draws with: its cjk view (account only, its own firmware size). Asked before
    # anything is written, so a font for another build stops here
    table = None
    link = None
    try:
        link = debuglink.Link(args.port) if args.port else None
        if link is None:
            p = debuglink.probe(log=None) if not args.no_probe else None
            link = debuglink.Link(p["port"]) if p else None
        if link is not None:
            table = link.font_table()
    except Exception:
        table = None		# a radio in its bootloader, or one whose build has no cjk view: nothing to compare
    finally:
        # The rows below go through stubtool, which opens the same port itself. Windows gives a COM port to one
        # handle: leaving this one open made every write fail with PermissionError(13) "access denied" right after
        # the checks passed (seen on a Windows DM-1701). Linux allows the second open, which is why it went unnoticed
        if link is not None:
            link.close()
    if table:
        # The view names the table by its character count and, when the glyphs live in the data flash, the row's
        # address and the index hash; the cell is the build's CONFIG_CJK_CELL and is not reported, so it is not
        # checked here (a font for another cell fails the index hash or the count first)
        say("firmware  %s draws %s characters%s" % (b.name, table.get("glyphs"),
                                                    (", glyphs at 0x%X" % table["addr"]) if table.get("addr") else ""))
        for what, path, meta in fonts:
            if meta is None:
                continue
            if table.get("glyphs") != meta.get("glyphs"):
                raise UsageError(
                    "%s draws %s characters and %s holds %s: flash the firmware built with this font (both come from "
                    "one run of tools/cjkfont.py)" % (b.name, table.get("glyphs"), path, meta.get("glyphs")))
            if table.get("index_hash") is not None and meta.get("index_hash") is not None and \
                    table["index_hash"] != int(meta["index_hash"], 0):
                raise UsageError("the radio's index hash is 0x%08X and %s was built with %s: they must come from the "
                                 "same run of tools/cjkfont.py" % (table["index_hash"], path, meta["index_hash"]))
            say("ok        %s matches the firmware's index" % path)
    else:
        warn("the radio did not report its glyph table (not running, or a build without CONFIG_DEBUGLINK): "
             "the font's index can't be checked against it")

    # The firmware first: a radio whose rows are already right needs no second step, and one whose firmware just
    # changed has the index the blobs are then checked against
    if args.image:
        # cmd_flash's own arguments, as this command settles them: the codec kept, nothing downloaded, the board and
        # port the user gave. --dry-run here means "check and print", so the firmware is left for the caller to flash
        if args.dry_run:
            say("dry run   would flash %s (kept codec), then the rows below" % args.image)
        else:
            fl = argparse.Namespace(image=args.image, board=args.board, port=args.port, option=args.option,
                                    no_probe=args.no_probe, codec="keep", release=None, manifest=None, repo=None,
                                    stock=None, stock_installed=None, key=None, yes=True, wait=120, route="auto",
                                    dry_run=False, no_verify=False, no_version_read=False, no_reporting=True,
                                    simulate=None)
            rc = cmd_flash(fl)
            if rc:
                return rc
    # The font rows go through the stub the same way `rfoundry font` does: the radio is running RadioFoundry by now
    # (the flash above left it there), so --rfoundry-enter loads the stub over the debug link and jumps to it. The port
    # is looked for here when --port was not given: the window calls prepare with none, and the read-back below needs
    # the same port, which cannot be found at all while the stub is in charge of the radio
    port = args.port
    if fonts and not port and not args.dry_run:
        found = debuglink.probe(log=None)
        if found is None:
            raise UsageError("no radio running RadioFoundry answered, and the glyph rows are written through it: "
                             "switch the radio on (not in its bootloader), connect the cable, and try again")
        port = found["port"]
    for i, (what, path, _meta) in enumerate(fonts):
        # --boot reset on the last row only: the stub has no power switch, so a radio left in it answers no knob
        # (owner, 2026-12-02), and a reset between two rows would mean entering the stub again for the second.
        # The first row enters the stub over the debug link; the radio is IN the stub afterwards, so the rows after
        # it attach to the stub that is running. Asking that stub to answer the debug link's VERSION (what
        # --rfoundry-enter does first) only times out: the second row of every two-row write failed that way.
        argv = ["--board", b.id, "--font-row", what, "--write-font", path]
        if i == 0:
            argv += ["--rfoundry-enter"]
            if port:
                # the debug link's port: that is where the running RadioFoundry answers
                argv.insert(0, port)
        else:
            # No port: the radio is in the stub, which comes back under 1FC9:0094 on a COM name that may differ from
            # the debug link's, so stubtool finds it (--attach without a port).
            argv += ["--attach"]
        if i == len(fonts) - 1:
            argv += ["--boot", "reset"]
        if args.dry_run:
            say("dry run   would write %s to the %s row: stubtool.py %s" % (path, what, " ".join(argv)))
            continue
        say("%-9s %s" % (what, path))
        # The write verifies every sector back by CRC itself (spi_write), so there is no second pass here: the stub
        # takes the radio over on this call, and a follow-up invocation would have to find the port it came back on
        rc = serialflash.tool("stubtool").main(argv)
        if rc:
            return rc
        say("ok        %s written and verified" % what)
    if not fonts and not args.image:
        raise UsageError("nothing to do: give an image, --font, or --pinyin")
    say("done      the radio draws Chinese")
    return 0


def cmd_detect(args):
    p = debuglink.probe(args.port, log=say) if not args.no_probe else None
    if p:
        say("RadioFoundry      %s on %s: git %s, codec %s" % (p.get("board"), p["port"], p.get("git"), p.get("codec")))
    elif debuglink.find_ports() is None:
        say("RadioFoundry      (pyserial not installed: not checked)")
    else:
        say("RadioFoundry      no radio running RadioFoundry on USB")
    usb = dfumod.import_usb()
    # every USB DFU bootloader the registry knows, each USB id once (radios of one vendor share theirs)
    cands = [boards.get(args.board)] if args.board else boards.by(family="usb-dfu")
    devs, ids = [], []
    for b in cands:
        if b.dfu_ids not in ids:
            ids.append(b.dfu_ids)
            devs += [(b, d) for d in dfumod.find(usb, b)]
    if not devs:
        say("DFU      no bootloader (%s) found" % ", ".join("%04X:%04X" % i for i in ids))
        return 0 if p else 1
    for board, dev in devs:
        fp = dfumod.fingerprint(usb, dev)
        say("DFU      %04X:%04X string 1 %r, manufacturer %r, product %r, serial %r"
            % (board.dfu_ids + (fp["string1"], fp["manufacturer"], fp["product"], fp["serial"])))
        for i in fp["interfaces"]:
            say("         layout %r" % i)
        if dfumod.normal_mode(fp["interfaces"], None if args.board is None else board):
            say("         the radio switched on normally, not its bootloader: rfoundry won't flash it")
        elif "AnyRoad" in (fp["string1"] or ""):
            say("         a TYT/Baofeng AnyRoad bootloader (DM-1701, MD-UV380, MD-9600 and others share it; the model "
                "isn't reported, rfoundry goes by the image, the debug link probe or --board)")
        else:
            say("         not the radio's own bootloader (ST's ROM loader?): rfoundry won't flash it")
    return 0


def cmd_key(args):
    if not args.stock:
        p = None if args.board else debuglink.probe(args.port, log=say)
        board = (p and boards.from_debuglink_name(p.get("board") or "")) or pick_board(args.board, "key")
        key = bootkey.from_radio(board, args.port, log=say)
        if not key:
            raise UsageError("no radio running RadioFoundry gave the %s bootloader key: connect it, or use --stock FILE"
                             % board.name)
        key = dfumod.check_key(key, board)
        say("key      read from the radio's bootloader and verified (SHA-256 %s...)" % board.key_sha256[:16])
    else:
        with open(os.path.expanduser(args.stock), "rb") as f:
            stock = f.read()
        if not stockfw.is_container(stock):
            raise UsageError("%s is not a stock firmware file: the key comes from the stock file or the radio, never "
                             "from a flash readout" % args.stock)
        what = stockfw.identify(stock)
        say("stock    %s" % (what or "unknown file (trying anyway)"))
        board = stock_board(stock, args.board)
        prof = stockfw.PROFILES.get(stockfw.sha256(stock))
        if prof is not None and stockfw.codec_only(prof):
            raise UsageError(stockfw.codec_only(prof))
        try:
            key = dfumod.check_key(stockfw.derive_key(stock, board.key_sha256), board)
        except stockfw.StockError as e:
            raise UsageError(str(e))
        say("key      derived and verified (SHA-256 %s...)" % board.key_sha256[:16])
    out = state.key_path(board.id) if args.save else args.output
    if not out:
        say("(use -o FILE or --save to keep it; flash commands also get it from --stock or from the radio each time)")
        return 0
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(key)
    say("wrote    %s (keep it to yourself; never commit it)" % out)
    return 0


def cmd_merge(args):
    with open(os.path.expanduser(args.image), "rb") as f:
        image = f.read()
    with open(os.path.expanduser(args.stock), "rb") as f:
        stock = f.read()
    board = stock_board(stock, args.board)
    key = None
    prof = stockfw.PROFILES.get(stockfw.sha256(stock))
    if stockfw.is_container(stock) and not (prof and stockfw.codec_only(prof)):	# a codec-only file: its own key
        key = (dfumod.load_key(args.key, board) if args.key
               else dfumod.check_key(stockfw.derive_key(stock, board.key_sha256), board))
    # a release image comes with its manifest: check the two belong together
    man_path = os.path.splitext(os.path.expanduser(args.image))[0] + ".json"
    if os.path.exists(man_path):
        mf.verify(mf.load(man_path), image, board.id)
    prof, segs = stock_codec(stock, key, board.id)
    try:
        merged = stockfw.merge(image, prof, segs)
    except stockfw.StockError as e:
        raise UsageError(str(e))
    with open(args.output, "wb") as f:
        f.write(merged)
    say("wrote    %s (%d bytes, contains the proprietary codec: keep it to yourself)" % (args.output, len(merged)))
    return 0


def cmd_download(args):
    board = pick_board(args.board, "download")
    opts = resolve_options(args, board, None, need_all=True)
    img, man = relmod.fetch(board.image_id(opts), args.release, args.repo, dest=args.output, log=say)
    with open(img, "rb") as f:
        mf.verify(mf.load(man), f.read(), board.id)
    say("ok       %s\n         %s" % (img, man))
    return 0


BACKUP_BLOCK = 4096


def _backup_parts(board, what):
    """What a backup reads from `board`, as loader jobs: file, what, addr, opt (the loader's option), range_opt and the
    lo..hi byte offsets in that memory. Raises UsageError for a kind the board has no source for."""
    spec = getattr(board, "backup", None) or {}
    stub = getattr(board, "stub", None) or {}
    tool, rom = stub.get("tool"), board.rom_base
    spi = spec.get("spi_size") or 0
    parts = []
    if tool == "f4stub":
        if what in ("everything", "firmware"):
            parts.append({"file": "internal-flash.bin", "what": "internal-flash", "addr": board.app_base,
                          "opt": "--progmem", "range_opt": "--progmem-range",
                          "lo": board.app_base - rom, "hi": board.flash_end - rom})
        if what in ("everything", "codeplug"):
            size = spi if what == "everything" else min(spi, 0x120000)
            parts.append({"file": "spi-flash.bin", "what": "spi-flash", "addr": 0, "opt": "--q128",
                          "range_opt": "--q128-range", "lo": 0, "hi": size})
        if what in ("everything", "firmware", "calibration"):
            parts.append({"file": "security-registers.bin", "what": "security-registers", "addr": 0x1000,
                          "opt": "--secreg", "range_opt": None, "lo": 0, "hi": 768})
    elif tool == "stubtool":
        if what in ("everything", "firmware"):
            parts.append({"file": "program-memory.bin", "what": "c7000-progmem", "addr": rom, "opt": "--progmem",
                          "range_opt": "--progmem-range", "lo": 0, "hi": stub.get("progmem") or 0x100000})
        if what == "everything":
            if spi:
                parts.append({"file": "data-memory.bin", "what": "c7000-data", "addr": 0, "opt": "--q128",
                              "range_opt": "--q128-range", "lo": 0, "hi": spi})
            elif stub.get("nand"):
                parts.append({"file": "nand.bin", "what": "c7000-nand", "addr": 0, "opt": "--nand",
                              "range_opt": "--nand-range", "lo": 0, "hi": 0x10000000})
        # the stock codeplug's area: on its own for --what codeplug/calibration, else it is inside the data part
        cal = stub.get("calibration") or {}
        area = cal.get("area") if isinstance(cal, dict) else None
        if what in ("codeplug", "calibration"):
            if not area:
                raise UsageError("the %s keeps its calibration where this tool does not read it yet" % board.name)
            parts.append({"file": "original-channels.bin", "what": "c7000-data-start", "addr": 0,
                          "opt": "--q128", "range_opt": "--q128-range", "lo": 0, "hi": area})
    if not parts:
        raise UsageError("nothing to read from the %s for --what %s" % (board.name, what))
    return parts


def _stub_backup(board, probe, args, parts):
    """Read every part through the board's loader, one boot; returns the parts with their bytes."""
    from . import serialflash
    tool = serialflash.tool("stubtool")
    tmp = tempfile.mkdtemp(prefix="rfoundry-backup-")
    argv = []
    if args.port:
        argv.append(args.port)
    if probe:
        argv.append("--rfoundry-enter")
    argv += ["--board", board.id]
    paths = {}
    for p in parts:
        path = os.path.join(tmp, p["file"])
        paths[p["file"]] = path
        argv += [p["opt"], path]
        if p["range_opt"]:
            argv += [p["range_opt"], "%d:%d" % (p["lo"], p["hi"])]
    if not probe:
        argv += ["--wait", str(args.wait)]
    if any(p["opt"] == "--q128" or p["opt"] == "--nand" for p in parts):
        pass
    rc = tool.main(argv, raise_errors=True)
    if rc not in (0, None):
        raise UsageError("the flash loader failed (exit %s)" % rc)
    out = []
    for p in parts:
        with open(paths[p["file"]], "rb") as f:
            raw = f.read()
        size = p["hi"] - p["lo"]
        if len(raw) < size:
            raise UsageError("%s: the loader read %d bytes, wanted %d" % (p["file"], len(raw), size))
        out.append(dict(p, data=raw[p["lo"] % BACKUP_BLOCK:][:size] if p["lo"] % BACKUP_BLOCK else raw[:size]))
    return out


def cmd_backup(args):
    from . import backup as bk
    probe = None if args.no_probe else get_probe(args)
    board = boards.get(args.board) if args.board else None
    if probe:
        pb = boards.from_debuglink_name(probe.get("board") or "")
        if pb is not None:
            if board is not None and board.id != pb.id:
                raise UsageError("the radio is a %s, not the %s: refusing" % (pb.name, board.name))
            board = pb
    if board is None:
        raise UsageError("which radio? give --board, or connect a radio running RadioFoundry")
    stub = getattr(board, "stub", None) or {}
    if stub.get("tool") not in ("f4stub", "stubtool"):
        raise UsageError("the %s has no flash loader to read it with" % board.name)
    parts = _backup_parts(board, args.what)
    who = board.name
    if probe:
        who += " (RadioFoundry %s)" % (probe.get("git") or "?")
    say("radio    %s" % who)
    for p in parts:
        say("read     %-20s %s..%s (%d bytes)" % (p["what"], "0x%X" % p["lo"], "0x%X" % p["hi"], p["hi"] - p["lo"]))
    if args.dry_run:
        say("dry run: nothing was read")
        return 0
    if stub.get("tool") == "f4stub" and not probe:
        raise UsageError("the %s is read through its stub entry: turn it on with RadioFoundry running, then retry"
                         % board.name)
    if not probe and not args.port:
        raise UsageError("the radio is off or on its original firmware: give --port (its programming cable)")
    if probe and "STUB_ENTRY" not in (probe.get("features") or []):
        raise UsageError("the %s runs a build without stub entry: update it to a build with CONFIG_STUB_ENTRY, or "
                         "back it up from its original firmware before installing" % board.name)
    got = _stub_backup(board, probe, args, parts)
    radio = {"board": board.id, "name": board.name, "model": board.model}
    if probe:
        radio["uid"] = probe.get("uid")
        radio["version"] = probe.get("version") or probe.get("git")
    meta = {"radio": radio}
    if probe:
        meta["firmware_now"] = {"kind": "rfoundry", "git": probe.get("git"), "codec": probe.get("codec"),
                                "features": probe.get("features") or []}
    else:
        meta["firmware_now"] = {"kind": "stock", "version": args.stock_installed or None}
    blob = bk.make_bundle(meta, got, site={"git": None, "url": None})
    out = args.out or bk.default_dir()
    if os.path.isdir(out) or not out.lower().endswith(".zip"):
        os.makedirs(out, exist_ok=True)
        out = os.path.join(out, bk.bundle_name(meta))
    if bk.inside_git(os.path.dirname(os.path.abspath(out))):
        raise UsageError("%s is inside a git work tree: flash contents are never written there" % out)
    with open(out, "wb") as f:
        f.write(blob)
    say("saved    %s (%d bytes, %d parts)" % (out, len(blob), len(got)))
    return 0


def _wait_debug_link(seconds=40):
    """The port of the radio once it boots (the restore's second half needs its CPS)."""
    for _ in range(seconds * 2):
        ports = debuglink.find_ports()
        if ports:
            return ports[0]
        time.sleep(0.5)
    return None


def _stub_run(args, board, probe, extra):
    from . import serialflash
    tool = serialflash.tool("stubtool")
    argv = []
    if args.port:
        argv.append(args.port)
    if probe:
        argv.append("--rfoundry-enter")
    argv += ["--board", board.id] + extra
    if not probe:
        argv += ["--wait", str(args.wait)]
    rc = tool.main(argv, raise_errors=True)
    if rc not in (0, None):
        raise UsageError("the flash loader failed (exit %s)" % rc)


def _restore_codeplug(board, spi, port):
    """Write the codeplug regions of the backed-up SPI image, only the sectors that differ (protect checked)."""
    from . import serialflash
    cps = serialflash.tool("cps_client")
    sess = cps.open_cps(port)
    try:
        img = bytearray(spi[:0x120000])
        if len(img) < 0x120000:
            img += bytes([0xFF]) * (0x120000 - len(img))
        cur = sess.read_image(cps.REGIONS["radio"])
        n = len(cps.plan_write(img, cps.REGIONS["radio"], cur))
        if not n:
            say("codeplug nothing to write: the radio already holds the backup's")
            return
        sess.write_image(img, cps.REGIONS["radio"], base=cur, protect=board)
        say("codeplug %d sector(s) written and read back" % n)
    finally:
        sess.close()


def _restore_rows(board, spi, args, probe):
    """The Chinese face and pinyin rows from a full SPI read, when the board keeps them in the data flash."""
    stub = getattr(board, "stub", None) or {}
    todo = []
    for what in ("font", "pinyin"):
        row = stub.get(what)
        if not row:
            continue
        lo, hi = row
        if hi > len(spi):
            continue
        data = spi[lo:hi]
        if data == bytes([0xFF]) * len(data):
            continue
        todo.append((what, data))
    if not todo:
        return
    tmp = tempfile.mkdtemp(prefix="rfoundry-restore-")
    for what, data in todo:
        path = os.path.join(tmp, what + ".bin")
        with open(path, "wb") as f:
            f.write(data)
        _stub_run(args, board, probe, ["--write-font", path, "--font-row", what, "--boot", "reset"])
        say("%s     the %s row written (%d bytes)" % (what, what, len(data)))


def cmd_restore(args):
    from . import backup as bk
    with open(args.file, "rb") as f:
        doc, parts = bk.open_bundle(f.read())
    radio = doc.get("radio") or {}
    board = boards.get(radio.get("board") or args.board)
    if board is None:
        raise UsageError("the backup names no radio this rfoundry knows")
    if args.board and args.board != board.id:
        raise UsageError("the backup is for the %s, not the %s" % (board.name, args.board))
    probe = None if args.no_probe else get_probe(args)
    if probe:
        pb = boards.from_debuglink_name(probe.get("board") or "")
        if pb is not None and pb.id != board.id:
            raise UsageError("the radio is a %s, the backup is for the %s: refusing" % (pb.name, board.name))
    stub = getattr(board, "stub", None) or {}
    prog = parts.get("program-memory.bin")
    internal = parts.get("internal-flash.bin")
    spi = parts.get("spi-flash.bin") or parts.get("data-memory.bin")
    say("radio    %s" % board.name)

    if prog is not None and stub.get("tool") == "stubtool":
        lo = board.app_base - board.rom_base
        size = board.flash_end - board.app_base
        if len(prog) < lo + size:
            raise UsageError("program-memory.bin is %d bytes; the %s needs %d from 0x%X"
                             % (len(prog), board.name, lo + size, board.app_base))
        data = prog[lo:lo + size]
        say("plan     write %d bytes at 0x%08X, the application area (the boot ROM is never written)"
            % (len(data), board.app_base))
        if args.dry_run:
            say("dry run: nothing was written")
            return 0
        if not args.yes and not ask_yes("Write the program memory back now?", default=True):
            say("nothing done")
            return 1
        tmp = tempfile.mkdtemp(prefix="rfoundry-restore-")
        path = os.path.join(tmp, "progmem.bin")
        with open(path, "wb") as f:
            f.write(data)
        _stub_run(args, board, probe, ["--write-app", path, "--boot", "reset"])
        say("done     the radio restarts with the backed-up program memory")
        return 0

    if internal is None:
        raise UsageError("this backup has no internal flash or program memory to write")
    size = board.flash_end - board.app_base
    if len(internal) != size:
        raise UsageError("internal-flash.bin is %d bytes; the %s needs %d (0x%08X..0x%08X)"
                         % (len(internal), board.name, size, board.app_base, board.flash_end))
    p = planmod.make_plan(board, [(board.app_base, internal)], planmod.RESTORE)
    say("plan:")
    for line in p.describe():
        say("  " + line)
    if args.dry_run:
        say("dry run: nothing was erased or written")
        return 0
    if not args.yes and not ask_yes("Erase and write %d sector(s) now?" % len(p.erase), default=True):
        say("nothing done")
        return 1
    stock = load_stock(args) if getattr(args, "stock", None) else None
    if isinstance(stock, bytes):
        check_stock_for_board(stock, board)
    key = get_key(args, board, stock if isinstance(stock, bytes) else None)
    usb = dfumod.import_usb()
    dev = wait_for_dfu(usb, board, args.wait)
    check_bootloader(usb, dev, board)
    intf = dfumod.open_device(usb, dev)
    try:
        dfumod.Dfu(dev, intf, log=lambda m: say("         " + m)).run(p, key)
    finally:
        dfumod.release(usb, dev)
    state.forget_probe()
    say("done     the radio restarts with the backed-up firmware")

    if spi is not None:
        port = _wait_debug_link()
        if port is None:
            warn("the radio did not come back on its debug link: the codeplug was not written. Connect it and run "
                 "restore again")
            return 0
        try:
            _restore_codeplug(board, spi, port)
        except Exception as e:
            warn("the codeplug was not written (%s); the firmware is restored" % e)
        try:
            _restore_rows(board, spi, args, probe)
        except Exception as e:
            warn("the Chinese glyph rows were not written (%s); the firmware is restored" % e)
    return 0


def _was_stock_install(args, probe):
    """An install where the radio answered nothing over the debug link: it ran its original firmware (or another
    firmware this tool cannot read), so its stock codeplug is still in the SPI flash."""
    return probe is None and not args.no_probe and not getattr(args, "simulate", None)         and not getattr(args, "no_migrate", False)


def _migrate_stock_codeplug(board, args):
    """Bring the stock codeplug over after an install: read the SPI flash, convert the TYT layout, write the
    RadioFoundry records (codeplug_stock.py). The web installer's last install step did the same."""
    from . import codeplug_stock, serialflash
    spec = getattr(board, "backup", None) or {}
    if not spec.get("spi_size"):
        return
    port = _wait_debug_link()
    if port is None:
        warn("the codeplug was not migrated: the radio did not come back on its debug link")
        return
    cps = serialflash.tool("cps_client")
    try:
        sess = cps.open_cps(port)
        try:
            span = sess.read_image([(0, 0x1A0000)], image=bytearray(bytes([0xFF]) * 0x1A0000))
            got = codeplug_stock.migrate(span)
            if got is None:
                say("codeplug no stock codeplug in this radio: nothing to migrate")
                return
            conv, counts, notes = got
            cur = sess.read_image(cps.REGIONS["radio"])
            img = codeplug_stock.overlay(cur, conv)
            n = len(cps.plan_write(img, cps.REGIONS["radio"], cur))
            if not n:
                say("codeplug the radio already holds these records")
                return
            sess.write_image(img, cps.REGIONS["radio"], base=cur, protect=board)
            say("codeplug %d channel(s), %d contact(s), %d list(s), %d zone(s) migrated"
                % (counts["channels"], counts["contacts"], counts["rxLists"], counts["zones"]))
            if notes:
                say("         notes: " + ", ".join(
                    "%s%s" % (k, "" if v == 1 else " x%d" % v) for k, v in sorted(notes.items())))
        finally:
            sess.close()
    except Exception as e:
        warn("the codeplug was not migrated (%s); the firmware is installed" % e)


def build_parser():
    ap = argparse.ArgumentParser(prog="rfoundry", description="Flash RadioFoundry onto a radio, keeping or "
                                 "writing the radio's own AMBE codec.", epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="rfoundry " + __version__)
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--board", help="radio model (%s); normally taken from the manifest and the radio" % ", ".join(sorted(boards.BOARDS)))
        p.add_argument("--port", help="the radio's serial port when it runs RadioFoundry (found by USB ID otherwise); DM-1801 "
                       "Pro, DM-32UV: the programming cable's port (found when it is the only USB-serial cable)")
        p.add_argument("--no-probe", action="store_true", help="don't ask a running RadioFoundry radio over its debug link")
        p.add_argument("--option", action="append", metavar="NAME=VALUE", help="a hardware build option, such as "
                       "BAND=vhf on the MD-380 (normally taken from the board name the radio reports)")

    f = sub.add_parser("flash", help="flash a release image", formatter_class=argparse.RawDescriptionHelpFormatter)
    f.add_argument("image", nargs="?", help="image file (.bin, with its .json manifest next to it, or with the codec merged in)")
    f.add_argument("--release", metavar="VERSION", help="download this release (v26.11, or latest) from GitHub")
    f.add_argument("--manifest", help="the manifest, when it isn't next to the image")
    f.add_argument("--repo", default=relmod.DEFAULT_REPO, help="GitHub repository (default %(default)s)")
    f.add_argument("--codec", choices=("auto", "keep", "merge"), default="auto",
                   help="auto (default): keep the radio's codec when that is known to be safe, else write it from "
                        "--stock; keep: never touch the codec sectors; merge: write the codec from --stock")
    f.add_argument("--stock", metavar="FILE", help="the radio's stock firmware file (codec source; also gives the key), "
                   "or a read of the radio's program flash while it ran its stock firmware (stub/stubtool.py PORT "
                   "--progmem FILE; the codec only)")
    f.add_argument("--stock-installed", metavar="VERSION",
                   help="the stock firmware the radio runs now, e.g. \"V02.06 CSV\" (instead of the question)")
    f.add_argument("--key", metavar="FILE", help="the 1024-byte bootloader key (else derived from --stock)")
    f.add_argument("--dry-run", action="store_true", help="print the sectors that would be erased and written; "
                   "touch nothing")
    f.add_argument("--yes", "-y", action="store_true", help="don't ask")
    f.add_argument("--wait", type=int, default=120, help="seconds to wait for the bootloader (default 120)")
    f.add_argument("--route", choices=serialflash.ROUTES, default=serialflash.AUTO,
                   help="DM-1801 Pro, DM-32UV: auto (default): the stub when the radio runs RadioFoundry with stub entry, else "
                        "Baofeng's update mode; stub; bootloader (update mode, PTT and SK1 at power-on)")
    f.add_argument("--no-verify", action="store_true", help="don't check the radio after it restarts")
    f.add_argument("--no-version-read", action="store_true",
                   help="a radio whose hardware revision follows its original firmware (board.toml "
                        "[flash.original_version]): don't read that firmware's version before the bootloader")
    f.add_argument("--no-reporting", action="store_true",
                   help="don't send the RadioFoundry project the radio model, build and result of this flash")
    f.add_argument("--no-migrate", action="store_true",
                   help="after installing over a stock radio, don't bring its codeplug over (the stock channels, "
                        "contacts and zones)")
    f.add_argument("--simulate", choices=("stock", "rfoundry-codec", "rfoundry-nocodec", "blank"),
                   help="run against a fake radio (testing: no USB); --stock synthetic gives a synthetic stock file")
    common(f)
    f.set_defaults(fn=cmd_flash)

    p = sub.add_parser("probe", help="ask a radio running RadioFoundry whether its codec can be kept")
    p.add_argument("--port")
    p.set_defaults(fn=cmd_probe)

    d = sub.add_parser("detect", help="look for the radio: running RadioFoundry and/or in its bootloader")
    common(d)
    d.set_defaults(fn=cmd_detect)

    fnt = sub.add_parser("font", help="write the CJK glyph bitmaps into the radio's data flash",
                         formatter_class=argparse.RawDescriptionHelpFormatter)
    fnt.add_argument("image", help="the glyph bitmaps tools/cjkfont.py --out-bin wrote")
    fnt.add_argument("--board", help="the radio (its board.toml names the font row)")
    fnt.add_argument("--port", help="serial port of the radio running RadioFoundry")
    fnt.add_argument("--pinyin", action="store_true", help="the file is the pinyin tables (tools/pinyin_table.py --out-bin) for the board's pinyin row, not the glyph bitmaps")
    fnt.add_argument("--check", action="store_true",
                     help="read the region back and compare it with the file, writing nothing: says whether this "
                          "file is the one the radio has")
    fnt.add_argument("--dry-run", action="store_true", help="print what would be written and stop")
    fnt.set_defaults(fn=cmd_font)

    vo = sub.add_parser("voice", help="voice prompts: write a voice pack into the radio's data flash",
                        formatter_class=argparse.RawDescriptionHelpFormatter,
                        epilog="The pack is what tools/voicepack.py build writes (docs/spec/voice-prompts.md 7). The "
                               "radio must run a RadioFoundry build with voice prompts (CONFIG_VOICE).")
    vsub = vo.add_subparsers(dest="voice_cmd", metavar="write")
    vsub.required = True
    vw = vsub.add_parser("write", help="write the pack, only the sectors that differ, each verified by CRC")
    vw.add_argument("pack", help="the voice pack tools/voicepack.py build wrote (voice-en.rfvp)")
    vw.add_argument("--board", help="the radio (its board.toml names the voice row)")
    vw.add_argument("--port", help="serial port of the radio running RadioFoundry")
    vw.add_argument("--check", action="store_true",
                    help="read the row back and compare it with the pack, writing nothing: says whether the radio has "
                         "this pack")
    vw.add_argument("--dry-run", action="store_true", help="check the pack, print what would be written and stop")
    vw.set_defaults(fn=cmd_voice)

    pr = sub.add_parser("prepare", help="a Chinese build in one go: the firmware, the glyph bitmaps and the pinyin "
                                        "tables, checked against each other and read back",
                        formatter_class=argparse.RawDescriptionHelpFormatter,
                        epilog="The font file is what tools/cjkfont.py --out-bin writes; it can't ship with the "
                               "firmware, the outline face it is rendered from is not ours to redistribute.")
    pr.add_argument("image", nargs="?", help="the firmware image (build/<board>/rfoundry_<board>.bin)")
    pr.add_argument("--font", help="the glyph bitmaps tools/cjkfont.py --out-bin wrote (with its .json beside it)")
    pr.add_argument("--pinyin", help="the pinyin tables tools/pinyin_table.py --out-bin wrote")
    pr.add_argument("--dry-run", action="store_true", help="check everything, print what would be written, write "
                                                          "nothing")
    common(pr)
    pr.set_defaults(fn=cmd_prepare)

    k = sub.add_parser("key", help="get the bootloader key from a radio running RadioFoundry, or from a stock firmware file")
    k.add_argument("--stock", help="derive it from this stock file instead of reading it from the radio")
    k.add_argument("--port")
    k.add_argument("-o", "--output")
    k.add_argument("--save", action="store_true", help="keep it in rfoundry's settings directory")
    k.add_argument("--board")
    k.set_defaults(fn=cmd_key)

    m = sub.add_parser("merge", help="write an image with the codec merged in, to a file (for other tools)")
    m.add_argument("image")
    m.add_argument("--stock", required=True, help="stock firmware file, or a program flash read of a radio on its "
                   "stock firmware")
    m.add_argument("--key")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("--board")
    m.set_defaults(fn=cmd_merge)

    g = sub.add_parser("log", help="read the crash log a radio kept from its last crash",
                       description="The crash log (docs/spec/crash-log.md), read over the debug link. A radio that "
                                   "reboots on its own writes what happened before it started again: the kind, the "
                                   "program counter and the registers. This is the only evidence of a crash that leaves "
                                   "nothing on the screen, so it is the first thing to read when a radio restarts.")
    g.add_argument("--port", help="serial port of the radio (default: the one with the debug link's USB ids)")
    g.add_argument("--save", action="store_true",
                   help="also write it to %s\\logs\\crash-<board>-<time>.txt, to send with a report" % state.config_dir())
    g.add_argument("--raw", action="store_true", help="every key the crash view returned, not only crash.*")
    g.set_defaults(fn=cmd_log)

    g = sub.add_parser("download", help="download a release image and manifest, verified")
    g.add_argument("--release", default="latest")
    g.add_argument("--repo", default=relmod.DEFAULT_REPO)
    g.add_argument("-o", "--output", help="directory (default: rfoundry's cache)")
    g.add_argument("--board")
    g.add_argument("--option", action="append", metavar="NAME=VALUE", help="a hardware build option (BAND=vhf)")
    g.set_defaults(fn=cmd_download)

    b = sub.add_parser("backup", help="read the radio into a backup file the same tools restore (rfoundry-backup/1)")
    b.add_argument("--out", help="the .zip file, or a folder for it (default: the desktop)")
    b.add_argument("--what", choices=("everything", "firmware", "codeplug", "calibration"), default="everything",
                   help="everything (default), firmware, codeplug or calibration")
    b.add_argument("--stock-installed", metavar="VERSION",
                   help="the stock firmware the radio runs, for the bundle's record")
    b.add_argument("--dry-run", action="store_true", help="print what would be read; read nothing")
    b.add_argument("--wait", type=int, default=120, help="seconds to wait for the radio to be switched on")
    common(b)
    b.set_defaults(fn=cmd_backup)

    r = sub.add_parser("restore", help="write a backup file back to the radio (rfoundry-backup/1)")
    r.add_argument("file", help="the .zip the backup command (or an earlier release's web installer) wrote")
    r.add_argument("--key", metavar="FILE", help="the 1024-byte bootloader key (else from --stock, the saved key, or the radio)")
    r.add_argument("--stock", metavar="FILE", help="the radio's stock firmware file, for the bootloader key")
    r.add_argument("--dry-run", action="store_true", help="print the sectors that would be written; touch nothing")
    r.add_argument("--yes", "-y", action="store_true", help="don't ask")
    r.add_argument("--wait", type=int, default=120, help="seconds to wait for the bootloader")
    common(r)
    r.set_defaults(fn=cmd_restore)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return 2
    try:
        return args.fn(args)
    except (UsageError, mf.ManifestError, planmod.PlanError, dfumod.DfuError, relmod.ReleaseError,
            stockfw.StockError, serialflash.SerialError, KeyError) as e:
        print("error: %s" % (e.args[0] if isinstance(e, KeyError) and e.args else e), file=sys.stderr)
        return 2
    except OSError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
