# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Read a zone out of a running radio over the debug link: its members, in the order the radio walks them.

The core view reports the zone's index, size and position, and the channel number and name at the position the radio
is on. Stepping zone_pos through every position reads the order the radio actually walks, which is the stored zone
record's order: the firmware reads zone_t.channels[] as stored and never sorts it (core/codeplug/codeplug.c,
codeplug_zone), so a list that reads 1,2,3,6,4,5 came out of the codeplug that way.

That is what answers "why is my zone out of order": the codeplug's zone record, not the firmware. The channel records
the zone names are read from are reported too, with the codeplug's own evidence counts.

  python3 tools/zone_order.py                    every zone, in slot order
  python3 tools/zone_order.py --zone 1           one zone
  python3 tools/zone_order.py --port COM7        name the port (usually not needed)
"""
import argparse
import sys
import time

sys.path.insert(0, "tools")
from rfoundry_debug import DebugLink, VIEW_SECTIONS, find_ports  # noqa: E402

CORE = VIEW_SECTIONS.index("core")
STORAGE = VIEW_SECTIONS.index("storage")


def core(dl):
    return dl.view_section(CORE)[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", help="the debug link's port (default: the one with the radio's USB ids)")
    ap.add_argument("--zone", type=int, default=None, help="the zone to read (default: all of them)")
    a = ap.parse_args()

    ports = [a.port] if a.port else find_ports()
    if not ports:
        print("no radio: connect it running RadioFoundry (the bootloader has no debug link)", file=sys.stderr)
        return 2
    dl = DebugLink(ports[0])
    try:
        v = core(dl)
        st = dl.view_section(STORAGE)[2]
        print("codeplug  %s, %s record(s) of evidence, %s read error(s)" %
              (st.get("codeplug.source", "?"), st.get("codeplug.evidence", "?"), v.get("ch_read_errors", "?")))
        print("zones     %s, on screen: %s with %s channel(s)" %
              (v.get("zone_count", "?"), v.get("zone_index", "?"), v.get("zone_size", "?")))
        print()
        zones = range(int(v.get("zone_count", 0))) if a.zone is None else [a.zone]
        for zi in zones:
            dl.zone(zi)
            time.sleep(0.3)
            z = core(dl)
            size = int(z.get("zone_size", 0))
            print("zone %d  %-20s  %d channel(s)" % (zi, z.get("zone_name", ""), size))
            if size == 0:
                print("   (empty)")
                continue
            order = []
            for pos in range(size):
                dl.zone_pos(pos)
                time.sleep(0.15)
                c = core(dl)
                order.append(c.get("channel_number", "?"))
                print("   %2d  channel %-4s  %s" % (pos, c.get("channel_number"), c.get("channel_name", "")))
            nums = [int(n) for n in order if n.isdigit()]
            runs = [i for i in range(1, len(nums)) if nums[i] < nums[i - 1]]
            if runs:
                print("   out of order at position %s: %s" % (", ".join(str(i) for i in runs), ", ".join(order)))
            print()
    finally:
        dl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
