# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The stock TYT codeplug, read from the radio's SPI flash, written into the RadioFoundry codeplug image.

A radio installed over its original firmware still holds the stock codeplug in the SPI flash: channels, contacts,
RX group lists, zones, the DMR ID and the boot text, in the TYT layout (docs/spec/codeplug-stock-tyt.md). This module
recognizes that layout in a dump, reads its records and builds the RadioFoundry image (docs/spec/open-firmware-cps.md
7) the way the web installer's migration did: every stock table replaced, DTMF contacts and APRS configurations
emptied, the radio's own settings and VFOs preserved by the caller. It is the Python port of the codeplug editor's
stock_tyt.js, used when a stock radio is installed.

The MD-UV380 family (DM-1701, RT84, MD-UV380/390, RT3S, MD-2017) and the MD-380 family share the record formats; only
the table addresses and counts differ (STOCK below).
"""
import struct

# RadioFoundry's image (open-firmware-cps.md 7.1): EEPROM image at 0, flash image at +0x20000
SPAN = 0x120000
EE = 0x00000
FL = 0x20000

LIMITS = {"channels": 1024, "zones": 68, "zoneChannels": 80, "contacts": 1024, "rxLists": 76,
          "rxListContacts": 32, "name": 16, "radioName": 8, "bootText": 16}

# The RadioFoundry records (records.js)
CH_SIZE = 56
CH_PER_BANK = 128
BANK0 = EE + 0x3780
BANK1 = FL + 0x7B1B0
BANK_STRIDE = 16 + CH_PER_BANK * CH_SIZE
GENERAL = EE + 0x00E0
BOOT_TEXT = EE + 0x7540
VFO = (EE + 0x7590, EE + 0x75C8)
ZONE_BITMAP = EE + 0x8010
ZONE_DATA = EE + 0x8030
ZONE_LAYOUT = EE + 0x806F
ZONE_RECORD = 0xB0
CONTACTS = FL + 0x87620
CONTACT_SIZE = 24
LIST_COUNTS = FL + 0x8D620
LISTS = FL + 0x8D6A0
LIST_SIZE = 80
ZONE_PER = 80

# Editor regions: what the converted image replaces (image.js EDITOR_REGIONS)
REGIONS = [(EE + 0x00080, EE + 0x06060), (EE + 0x07500, EE + 0x0B000), (FL + 0x00000, FL + 0x011A0),
           (FL + 0x7B000, FL + 0x8EE60), (EE + 0x0E000, EE + 0x0F000)]

# The stock layout (codeplug-stock-tyt.md 3.2): records 64/36/96/64/224 bytes
STOCK = {
    "tyt-uv380": {"channels": 0x110000, "nChannels": 3000, "contacts": 0x140000, "nContacts": 10000,
                  "lists": 0xEC20, "nLists": 250, "zones": 0x149E0, "nZones": 250, "zoneExt": 0x31000,
                  "size": 0x1A0000},
    "tyt-md380": {"channels": 0x1EE00, "nChannels": 1000, "contacts": 0x5F80, "nContacts": 1000,
                  "lists": 0xEC20, "nLists": 250, "zones": 0x149E0, "nZones": 250, "zoneExt": 0,
                  "size": 0x40000},
}
CH, CONTACT, LIST, ZONE, ZONE_EXT = 64, 36, 96, 64, 224
GENERAL_STOCK = {"boot1": 0x2040, "boot2": 0x2054, "boot_len": 10, "dmr_id": 0x2084, "name": 0x20B0, "name_len": 16}
RFOUNDRY_AREA = (0x11000, 0x1B000)

POWER_DEFAULT, POWER_LOW, POWER_HIGH = 0, 3, 9


def _u16(b, o):
    return b[o] | (b[o + 1] << 8)


def _put16(b, o, v):
    b[o] = v & 0xFF
    b[o + 1] = (v >> 8) & 0xFF


def _bcd(word, digits):
    v = 0
    for i in range(digits - 1, -1, -1):
        d = (word // 16 ** i) % 16
        if d > 9:
            return None
        v = v * 10 + d
    return v


def _to_bcd(v, digits):
    w = 0
    for i in range(digits):
        w += (v % 10) * 16 ** i
        v //= 10
    return w


def _get_freq(b, off):
    w = b[off] | (b[off + 1] << 8) | (b[off + 2] << 16) | (b[off + 3] << 24)
    v = _bcd(w, 8)
    return v * 10 if v else None


def _put_freq(b, off, hz):
    w = _to_bcd(int(round(hz / 10)), 8)
    b[off:off + 4] = bytes((w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF))


def _get_bcd_id(b, off):
    w = (b[off] << 24) | (b[off + 1] << 16) | (b[off + 2] << 8) | b[off + 3]
    v = _bcd(w, 8)
    return 0 if v is None or v > 0xFFFFFF else v


def _put_bcd_id(b, off, value):
    w = _to_bcd(value, 8)
    b[off:off + 4] = bytes(((w >> 24) & 0xFF, (w >> 16) & 0xFF, (w >> 8) & 0xFF, w & 0xFF))


def get_tone(b, off):
    v = b[off] | (b[off + 1] << 8)
    if v in (0, 0xFFFF):
        return ""
    if v & 0x8000:
        code = ""
        for i in (2, 1, 0):
            d = (v >> (4 * i)) & 0xF
            if d > 7:
                return ""
            code += str(d)
        return "D" + code + ("I" if v & 0x4000 else "N")
    if v & 0x4000:
        return ""
    tenths = _bcd(v, 4)
    if tenths is None or tenths < 300 or tenths > 3000:
        return ""
    return "%.1f" % (tenths / 10)


def _tone_word(text):
    t = (text or "").strip().upper()
    if not t or t in ("NONE", "OFF"):
        return 0xFFFF
    if t.startswith("D"):
        return 0x8000 | (0x4000 if t.endswith("I") else 0) | (int(t[1]) << 8) | (int(t[2]) << 4) | int(t[3])
    return _to_bcd(int(round(float(t) * 10)), 4)


def _put_tone(b, off, text):
    w = _tone_word(text)
    b[off] = w & 0xFF
    b[off + 1] = (w >> 8) & 0xFF


TEXT_TO_BYTE = {"\u2026": 0x80, "\u2192": 0x82, "\u2912": 0x84, "\u2913": 0x85}


def get_name(b, off, n):
    """The text a name field holds: Latin-1 bytes, font.h's glyph bytes, Chinese as UTF-8."""
    out = []
    i = 0
    while i < n:
        c = b[off + i]
        if c in (0x00, 0xFF):
            break
        if c in (0x80, 0x82, 0x84, 0x85):
            out.append({0x80: "\u2026", 0x82: "\u2192", 0x84: "\u2912", 0x85: "\u2913"}[c])
            i += 1
            continue
        if (c & 0xF0) == 0xE0 and i + 2 < n:
            c1, c2 = b[off + i + 1], b[off + i + 2]
            if (c1 & 0xC0) == 0x80 and (c2 & 0xC0) == 0x80:
                cp = ((c & 0x0F) << 12) | ((c1 & 0x3F) << 6) | (c2 & 0x3F)
                if cp >= 0x800:
                    out.append(chr(cp))
                    i += 3
                    continue
        out.append(chr(c))
        i += 1
    return "".join(out)


def put_name(b, off, n, text):
    """Write a name field: Latin-1 one byte, Chinese three, 0xFF padding, never half a character."""
    b[off:off + n] = b"\xFF" * n
    i = 0
    for ch in text or "":
        cp = ord(ch)
        if ch in TEXT_TO_BYTE:
            data = bytes((TEXT_TO_BYTE[ch],))
        elif cp == 0x81 or cp == 0x83:
            data = bytes((cp,))
        elif 0x20 <= cp < 0x7F or 0xA0 <= cp < 0xFF:
            data = bytes((cp,))
        elif 0x800 <= cp <= 0xFFFF:
            data = bytes((0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)))
        else:
            data = b"?"
        if i + len(data) > n:
            break
        b[off + i:off + i + len(data)] = data
        i += len(data)


# --- the stock side ---

def _utf16(b, off, n):
    text = []
    ok = True
    ended = False
    for i in range(n):
        c = _u16(b, off + 2 * i)
        if ended:
            if c != 0:
                ok = False
        elif c == 0:
            ended = True
        else:
            if c < 0x20 or c == 0xFFFF:
                ok = False
            text.append(chr(c))
    return "".join(text), ok


def _stock_text(b, off, n):
    text, ok = _utf16(b, off, n)
    return text if ok else ""


def _read_channel(r):
    mode = r[0] & 3
    name, name_ok = _utf16(r, 0x20, 16)
    if not name or mode not in (1, 2):
        return None
    return {"name": name, "name_ok": name_ok, "rx_hz": _get_freq(r, 0x10), "tx_hz": _get_freq(r, 0x14),
            "mode": "dmr" if mode == 2 else "fm", "bw": 25 if r[0] & 0x08 else 12.5,
            "rx_only": (r[1] & 0x02) != 0, "timeslot": 2 if ((r[1] >> 2) & 3) == 2 else 1,
            "cc": r[1] >> 4, "vox": (r[4] & 0x10) != 0, "high": (r[4] & 0x20) != 0,
            "contact": _u16(r, 6), "tot": r[8] * 15, "rx_list": r[0x0C], "scan": r[0x0A],
            "rx_tone": get_tone(r, 0x18), "tx_tone": get_tone(r, 0x1A)}


def _claimed(b):
    if len(b) < RFOUNDRY_AREA[1]:
        return False
    at = lambda a: bytes(b[a:a + 4])
    for a in range(RFOUNDRY_AREA[0], 0x19000, 256):
        if at(a) == b"OSET":
            return True
    return at(0x19000) in (b"OSET", b"OJNL", b"OJN2") or at(0x1A000) in (b"OSET", b"OJNL", b"OJN2")


def detect(b):
    """"tyt-uv380", "tyt-md380", or None: good channels outweigh broken ones in a family's table."""
    for fmt, L in STOCK.items():
        good = bad = 0
        for i in range(L["nChannels"]):
            a = L["channels"] + i * CH
            if a + CH > len(b):
                break
            c = _read_channel(b[a:a + CH])
            if not c:
                continue
            if c["name_ok"] and c["rx_hz"] and c["tx_hz"]:
                good += 1
            else:
                bad += 1
        if good and bad * 4 <= good:
            return fmt
    return None


def read(b, fmt):
    """The stock records in use, references as 1-based stock indexes."""
    L = STOCK[fmt]
    claimed = _claimed(b)
    out = {"general": {}, "channels": [], "contacts": [], "rx_lists": [], "zones": [], "claimed": claimed}
    g = GENERAL_STOCK
    out["general"] = {"radio_name": _stock_text(b, g["name"], g["name_len"]),
                      "dmr_id": b[g["dmr_id"]] | (b[g["dmr_id"] + 1] << 8) | (b[g["dmr_id"] + 2] << 16),
                      "boot1": _stock_text(b, g["boot1"], g["boot_len"]),
                      "boot2": _stock_text(b, g["boot2"], g["boot_len"])}
    if out["general"]["dmr_id"] == 0xFFFFFF:
        out["general"]["dmr_id"] = 0

    def rec(base, size, i):
        a = base + i * size
        if a + size > len(b):
            return None
        if claimed and a < RFOUNDRY_AREA[1] and a + size > RFOUNDRY_AREA[0]:
            return None
        return b[a:a + size]

    def indexes(r, off, n):
        out = []
        for i in range(n):
            x = _u16(r, off + 2 * i)
            if not x:
                break
            out.append(x)
        return out

    for i in range(L["nChannels"]):
        r = rec(L["channels"], CH, i)
        c = _read_channel(r) if r else None
        if c:
            out["channels"].append(dict(c, index=i + 1))
    for i in range(L["nContacts"]):
        r = rec(L["contacts"], CONTACT, i)
        if not r:
            break
        types = (None, "group", "private", "all")
        t = types[r[3] & 3]
        name = _stock_text(r, 4, 16)
        if t and name:
            out["contacts"].append({"index": i + 1, "name": name, "type": t,
                                    "id": r[0] | (r[1] << 8) | (r[2] << 16)})
    for i in range(L["nLists"]):
        r = rec(L["lists"], LIST, i)
        name = _stock_text(r, 0, 16) if r else ""
        if name:
            out["rx_lists"].append({"index": i + 1, "name": name, "contacts": indexes(r, 0x20, 32)})
    for i in range(L["nZones"]):
        r = rec(L["zones"], ZONE, i)
        name = _stock_text(r, 0, 16) if r else ""
        if not name:
            continue
        a = indexes(r, 0x20, 16)
        bl = []
        x = rec(L["zoneExt"], ZONE_EXT, i) if L["zoneExt"] else None
        if x:
            if len(a) == 16:
                a = a + indexes(x, 0, 48)
            bl = indexes(x, 0x60, 64)
        out["zones"].append({"index": i + 1, "name": name, "a": a, "b": bl})
    return out


def _keep_wanted(rows, max_n, wanted):
    if len(rows) <= max_n:
        return rows
    keep = {r["index"] for r in (r for r in rows if r["index"] in wanted)}
    keep = set(list(keep)[:max_n])
    for r in rows:
        if len(keep) >= max_n:
            break
        keep.add(r["index"])
    return [r for r in rows if r["index"] in keep]


def _shorten(text, n, notes):
    if len(text) <= n:
        return text
    notes["shortened"] = notes.get("shortened", 0) + 1
    return text[:n]


# --- the RadioFoundry side ---

def blank_image():
    b = bytearray(b"\xFF" * SPAN)
    b[EE + 0x3780:EE + 0x3790] = b"\x00" * 16
    for bank in range(1, 8):
        a = FL + 0x7B1B0 + (bank - 1) * BANK_STRIDE
        b[a:a + 16] = b"\x00" * 16
    b[EE + 0x8010:EE + 0x8030 + 68 * ZONE_RECORD] = b"\x00" * (0x20 + 68 * ZONE_RECORD)
    b[FL + 0x8D620:FL + 0x8D620 + 76] = b"\x00" * 76
    return b


def _channel_addr(n):
    bank = (n - 1) // CH_PER_BANK
    base = BANK0 if bank == 0 else BANK1 + (bank - 1) * BANK_STRIDE
    return base + 16 + ((n - 1) % CH_PER_BANK) * CH_SIZE


def _blank_channel():
    r = bytearray(CH_SIZE)
    r[0:16] = bytes([0xFF]) * 16
    _put16(r, 0x20, 0xFFFF)
    _put16(r, 0x22, 0xFFFF)
    r[0x28] = 0x16
    return r


def _clamp(v, lo, hi):
    v = int(round(v or 0))
    return lo if v < lo else hi if v > hi else v


def _write_channel(r, c):
    _put_name = put_name
    _put_name(r, 0, 16, c["name"])
    _put_freq(r, 0x10, c["rx_hz"])
    _put_freq(r, 0x14, c["tx_hz"])
    r[0x18] = 1 if c["mode"] == "dmr" else 0
    r[0x19] = _clamp(c.get("power", 0), 0, 255)
    r[0x1B] = _clamp(-(-(c.get("tot") or 0) // 15), 0, 255)
    _put_tone(r, 0x20, c.get("rx_tone", ""))
    _put_tone(r, 0x22, c.get("tx_tone", ""))
    r[0x33] = (r[0x33] & ~0x76) | (0x02 if c.get("bw") == 25 else 0) | (0x04 if c.get("rx_only") else 0) | \
              (0x10 if c.get("all_skip") else 0) | (0x20 if c.get("zone_skip") else 0) | (0x40 if c.get("vox") else 0)
    r[0x37] = _clamp(c.get("squelch", 0), 0, 21)
    r[0x2C] = (r[0x2C] & 0xF0) | (c.get("cc", 0) & 0x0F)
    r[0x31] = (r[0x31] & ~0x40) | (0x40 if c.get("timeslot") == 2 else 0)
    _put16(r, 0x2E, c.get("contact") or 0)
    r[0x2B] = _clamp(c.get("rx_list") or 0, 0, 255)
    r[0x2D] = _clamp(c.get("aprs") or 0, 0, 255)
    r[0x26] = (r[0x26] & ~0xEF) | (0x08 if c.get("use_location") else 0) | (0x04 if c.get("dmo") else 0)
    # the fields the stock import leaves at zero, written as the editor's encodeChannel writes them
    r[0x30] = (r[0x30] & ~0x0F)
    r[0x25] = 0
    r[0x2A] = 0
    r[0x1D] = r[0x1C] = r[0x1A] = 0
    r[0x24] = r[0x1F] = r[0x1E] = 0
    if not c.get("dmr_id"):
        r[0x27], r[0x28], r[0x29] = 0x00, 0x16, 0x00


def _write_contact(b, n, c):
    a = CONTACTS + (n - 1) * CONTACT_SIZE
    r = bytearray(b[a:a + CONTACT_SIZE])
    put_name(r, 0, 16, c["name"])
    _put_bcd_id(r, 0x10, 0xFFFFFF if c["type"] == "all" else c["id"])
    r[0x14] = ("group", "private", "all").index(c["type"])
    r[0x15] = 0
    r[0x16] = 0
    r[0x17] = 0x01
    b[a:a + CONTACT_SIZE] = r


def _write_list(b, n, l):
    a = LISTS + (n - 1) * LIST_SIZE
    r = bytearray(LIST_SIZE)
    put_name(r, 0, 16, l["name"])
    for i, x in enumerate(l["contacts"][:32]):
        _put16(r, 16 + 2 * i, x)
    b[a:a + LIST_SIZE] = r


def _write_zone(b, slot, z):
    b[ZONE_BITMAP + (slot >> 3)] |= 1 << (slot & 7)
    n = 16 + 2 * ZONE_PER
    a = ZONE_DATA + slot * n
    r = bytearray(n)
    put_name(r, 0, 16, z["name"])
    for i, x in enumerate(z["channels"][:ZONE_PER]):
        _put16(r, 16 + 2 * i, x)
    b[a:a + n] = r


def convert(spi, fmt):
    """The RadioFoundry image for the stock codeplug in `spi`: (image, counts, notes)."""
    s = read(spi, fmt)
    notes = {}
    channels = [c for c in s["channels"] if c["rx_hz"] and c["tx_hz"]]
    bad = len(s["channels"]) - len(channels)
    if bad:
        notes["bad_frequency"] = bad
    if len(channels) > LIMITS["channels"]:
        notes["too_many_channels"] = len(channels) - LIMITS["channels"]
        channels = channels[:LIMITS["channels"]]
    tot_off = len([c for c in channels if not c["tot"]])
    if tot_off:
        notes["tot_off"] = tot_off
    if any(c.get("scan") for c in channels):
        notes["scan_lists"] = 1
    if s["claimed"]:
        notes["settings_area"] = 1

    list_refs = {c["rx_list"] for c in channels if c["mode"] == "dmr" and c["rx_list"]}
    lists = _keep_wanted(s["rx_lists"], LIMITS["rxLists"], list_refs)
    if len(s["rx_lists"]) > len(lists):
        notes["too_many_rxLists"] = len(s["rx_lists"]) - len(lists)
    contact_refs = {c["contact"] for c in channels if c["mode"] == "dmr" and c["contact"]}
    for l in lists:
        contact_refs |= set(l["contacts"])
    contacts = _keep_wanted(s["contacts"], LIMITS["contacts"], contact_refs)
    if len(s["contacts"]) > len(contacts):
        notes["too_many_contacts"] = len(s["contacts"]) - len(contacts)

    contact_of = {}
    rc = []
    for i, c in enumerate(contacts, 1):
        x = {"number": i, "name": _shorten(c["name"], LIMITS["name"], notes), "id": c["id"], "type": c["type"]}
        contact_of[c["index"]] = i
        rc.append(x)
    list_of = {}
    rl = []
    for i, l in enumerate(lists, 1):
        members = [contact_of[x] for x in l["contacts"] if x in contact_of]
        if len(members) > LIMITS["rxListContacts"]:
            notes["list_cut"] = notes.get("list_cut", 0) + 1
        x = {"number": i, "name": _shorten(l["name"], LIMITS["name"], notes),
             "contacts": members[:LIMITS["rxListContacts"]]}
        list_of[l["index"]] = i
        rl.append(x)
    ch_of = {}
    rch = []
    for i, c in enumerate(channels, 1):
        dmr = c["mode"] == "dmr"
        x = {"number": i, "name": _shorten(c["name"], LIMITS["name"], notes), "rx_hz": c["rx_hz"],
             "tx_hz": c["tx_hz"], "mode": c["mode"], "power": POWER_HIGH if c["high"] else POWER_LOW,
             "tot": c["tot"], "rx_tone": "" if dmr else c["rx_tone"], "tx_tone": "" if dmr else c["tx_tone"],
             "bw": 12.5 if dmr else c["bw"], "rx_only": c["rx_only"], "vox": c["vox"], "squelch": 0,
             "cc": c["cc"] if dmr else 0, "timeslot": c["timeslot"] if dmr else 1,
             "contact": contact_of.get(c["contact"]) if dmr else None,
             "rx_list": list_of.get(c["rx_list"]) if dmr else None}
        ch_of[c["index"]] = i
        rch.append(x)
    zones = []
    for z in s["zones"]:
        a = [ch_of[x] for x in z["a"] if x in ch_of]
        bl = [ch_of[x] for x in z["b"] if x in ch_of]
        if bl:
            zones.append({"name": _shorten(z["name"] + " A", LIMITS["name"], notes), "channels": a})
            zones.append({"name": _shorten(z["name"] + " B", LIMITS["name"], notes), "channels": bl})
        else:
            zones.append({"name": _shorten(z["name"], LIMITS["name"], notes), "channels": a})
    for z in zones:
        if len(z["channels"]) > LIMITS["zoneChannels"]:
            notes["zone_cut"] = notes.get("zone_cut", 0) + 1
            z["channels"] = z["channels"][:LIMITS["zoneChannels"]]
    if len(zones) > LIMITS["zones"]:
        notes["too_many_zones"] = len(zones) - LIMITS["zones"]
        zones = zones[:LIMITS["zones"]]

    img = blank_image()
    for n, c in enumerate(rch, 1):
        addr = _channel_addr(n)
        bank = (n - 1) // CH_PER_BANK
        base = BANK0 if bank == 0 else BANK1 + (bank - 1) * BANK_STRIDE
        k = (n - 1) % CH_PER_BANK
        img[base + (k >> 3)] |= 1 << (k & 7)
        r = bytearray(img[addr:addr + CH_SIZE])
        if _get_freq(r, 0x10) is None:
            r = _blank_channel()
        _write_channel(r, c)
        img[addr:addr + CH_SIZE] = r
    for n, c in enumerate(rc, 1):
        _write_contact(img, n, c)
    for n, l in enumerate(rl, 1):
        _write_list(img, n, l)
        img[LIST_COUNTS + n - 1] = min(255, len(l["contacts"]) + 1)
    for slot, z in enumerate(zones):
        _write_zone(img, slot, z)
    g = s["general"]
    put_name(img, GENERAL, 8, _shorten(g["radio_name"], LIMITS["radioName"], notes))
    if g["dmr_id"]:
        _put_bcd_id(img, GENERAL + 8, g["dmr_id"])
    put_name(img, BOOT_TEXT, 16, _shorten(g["boot1"], LIMITS["bootText"], notes))
    put_name(img, BOOT_TEXT + 16, 16, _shorten(g["boot2"], LIMITS["bootText"], notes))
    counts = {"channels": len(rch), "contacts": len(rc), "rxLists": len(rl), "zones": len(zones)}
    return img, counts, notes


SETTINGS_BLOCK = (0x604B, 0x6060)


def overlay(current, converted):
    """The radio's image with the converted codeplug's regions: the VFO pair and the radio's settings area kept, as the
    web installer's migration did (writeRanges minus the settings block)."""
    out = bytearray(current)
    if len(out) < SPAN:
        out += bytes([0xFF]) * (SPAN - len(out))
    vfo = [bytes(out[a:a + CH_SIZE]) for a in VFO]
    settings = bytes(out[0xE000:0xF000])
    block = bytes(out[SETTINGS_BLOCK[0]:SETTINGS_BLOCK[1]])
    for lo, hi in REGIONS:
        out[lo:hi] = converted[lo:hi]
    for a, keep in zip(VFO, vfo):
        out[a:a + CH_SIZE] = keep
    out[0xE000:0xF000] = settings
    out[SETTINGS_BLOCK[0]:SETTINGS_BLOCK[1]] = block
    return out


def migrate(spi, board_id):
    """The RadioFoundry image for a stock SPI dump, or None when it holds no stock codeplug this module reads."""
    fmt = detect(spi[:STOCK["tyt-uv380"]["size"]] if len(spi) >= STOCK["tyt-uv380"]["size"] else spi)
    if fmt is None:
        return None
    return convert(spi, fmt)
