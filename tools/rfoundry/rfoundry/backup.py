# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Backup bundles: everything read from a radio, in one zip the user keeps (rfoundry-backup/1).

The desktop flasher's Back Up writes one of these and Restore takes it back. The layout is the retired web flasher's
(docs/dev/web-flasher.md, "Backup bundles"), so a bundle made by an earlier release's browser installer still opens, and
the Codeplug Editor and tools/backup_codeplug.py keep reading it:

  backup.json              what is in the bundle: the radio, its firmware, each part's address, size, SHA-256 and
                           whether the read completed
  README.txt               the same in words, for the owner
  <part>.bin               the parts themselves (internal-flash, spi-flash, security-registers, ...)

A part is a dict: file, what, addr (int), data (bytes), complete (bool). A bundle is a zip of bytes; nothing here
touches a radio or the network.
"""
import hashlib
import io
import json
import os
import zipfile
from datetime import datetime, timezone

FORMAT = "rfoundry-backup/1"
LEGACY_FORMAT = "odr-backup/1"		# bundles made before the project was renamed: same layout, the old id
BUNDLE_JSON = "backup.json"
README = "README.txt"


class BackupError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def describe_firmware(f):
    """One line for a firmware_now / firmware_before record, as the README and the restore plan name it."""
    if not f:
        return "unknown"
    if f.get("kind") == "rfoundry":
        return ("RadioFoundry %s (codec %s)" % (f.get("git") or "", f.get("codec") or "?")).strip()
    if f.get("kind") == "stock":
        return "stock %s" % (f.get("version") or "(version unknown)")
    if f.get("kind") == "openfw":
        return "another open firmware %s" % (f.get("git") or "?")
    return "unknown"


def _readme(meta, doc):
    radio = meta.get("radio") or {}
    named = radio.get("name") or radio.get("model") or radio.get("board") or "radio"
    lines = ["RadioFoundry backup of a %s, %s" % (named, doc["created"])]
    chip = radio.get("chip") or {}
    if chip.get("uid"):
        lines.append("Chip UID %s" % chip["uid"])
    lines.append("Firmware when the backup was taken: %s" % describe_firmware(meta.get("firmware_now")))
    if meta.get("firmware_before"):
        lines.append("Firmware before RadioFoundry was installed: %s" % describe_firmware(meta["firmware_before"]))
    lines += ["", "Keep this file. Restore writes the radio back from it.",
              "It contains your radio's calibration and codeplug. Do not share it.", ""]
    for p in doc["parts"]:
        lines.append("%s: %s at %s, %d bytes%s, sha256 %s" % (
            p["file"], p["what"], p["addr"], p["size"], "" if p["complete"] else " (incomplete read)", p["sha256"]))
    return "\n".join(lines) + "\n"


def make_bundle(meta, parts, site=None, created=None):
    """The zip bytes for `parts` (dicts: file, what, addr, data, complete). meta: radio, firmware_now, ..."""
    if not parts:
        raise BackupError("a backup needs at least one part")
    seen = set()
    listed = []
    files = []
    for p in parts:
        name = p["file"]
        if name in seen:
            raise BackupError("two parts named %s" % name)
        seen.add(name)
        data = p["data"]
        listed.append({"file": name, "what": p["what"], "addr": "0x%X" % p["addr"], "size": len(data),
                       "sha256": hashlib.sha256(data).hexdigest(), "complete": bool(p.get("complete", True))})
        files.append((name, data))
    doc = {"format": FORMAT, "created": created or _now(),
           "tool": {"site": (site or {}).get("git", ""), "url": (site or {}).get("url", "")}}
    doc.update(meta)
    doc["parts"] = listed
    items = [(BUNDLE_JSON, json.dumps(doc, indent=1).encode("utf-8")), (README, _readme(meta, doc).encode("utf-8"))]
    items += files
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in items:
            z.writestr(name, data)
    return buf.getvalue()


def _folder(names):
    """The prefix where backup.json sits: "" at the top, "name/" for a bundle unpacked and zipped again (macOS does
    that by itself), None when this is not a bundle (none, or several)."""
    if BUNDLE_JSON in names:
        return ""
    found = [n for n in names if not n.startswith("__MACOSX/") and n.endswith("/" + BUNDLE_JSON)]
    return found[0][:-len(BUNDLE_JSON)] if len(found) == 1 else None


def open_bundle(data):
    """(doc, {file: bytes}) from a bundle's zip bytes; every part checked against its SHA-256.

    Raises BackupError for anything that is not one bundle, or for a part whose bytes changed."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BackupError("not a backup: it is not a zip file")
    with z:
        names = z.namelist()
        folder = _folder(names)
        if folder is None:
            raise BackupError("not a backup: no single backup.json inside")
        try:
            doc = json.loads(z.read(folder + BUNDLE_JSON).decode("utf-8"))
        except (ValueError, KeyError) as e:
            raise BackupError("backup.json cannot be read: %s" % e)
        if doc.get("format") not in (FORMAT, LEGACY_FORMAT):
            raise BackupError("not a RadioFoundry backup (format %r)" % doc.get("format"))
        parts = {}
        for p in doc.get("parts") or []:
            name = p.get("file")
            try:
                blob = z.read(folder + name)
            except KeyError:
                raise BackupError("the bundle is missing %s" % name)
            if hashlib.sha256(blob).hexdigest() != p.get("sha256"):
                raise BackupError("%s changed since the backup was written (sha256 differs)" % name)
            if len(blob) != p.get("size"):
                raise BackupError("%s is %d bytes, the backup says %d" % (name, len(blob), p.get("size")))
            parts[name] = blob
        if not parts:
            raise BackupError("the bundle has no parts")
        return doc, parts


def part(doc, parts, what):
    """The first complete part of a kind ("internal-flash", "spi-flash", ...), or None."""
    for p in doc.get("parts") or []:
        if p.get("what") == what and parts.get(p.get("file")) is not None:
            if p.get("complete"):
                return p, parts[p["file"]]
            return p, parts[p["file"]]
    return None


def bundle_name(meta, when=None):
    """Model_Backup_YYYY-MM-DD.zip as the owner sees it: letters and digits only, local date."""
    when = when or datetime.now()
    radio = meta.get("radio") or {}
    model = "".join(c for c in str(radio.get("model") or radio.get("board") or "Radio") if c.isalnum()) or "Radio"
    uid = "".join(c for c in str(radio.get("uid") or "") if c in "0123456789abcdefABCDEF")[-8:]
    kind = ("Original" + ("_" + uid if uid else "")) if meta.get("original_backup") else "Backup"
    return "%s_%s_%04d-%02d-%02d.zip" % (model, kind, when.year, when.month, when.day)


def default_dir():
    """Where a bundle goes when the user gives no path: the desktop or home, never inside a checkout."""
    home = os.path.expanduser("~")
    desktop = os.path.join(home, "Desktop")
    return desktop if os.path.isdir(desktop) else home


def inside_git(path):
    """True when path is inside a git work tree: flash contents are never written there (st/f4stub carry the same
    rule for the sectors they save)."""
    d = os.path.abspath(path if os.path.isdir(path) else os.path.dirname(path))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return True
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent
