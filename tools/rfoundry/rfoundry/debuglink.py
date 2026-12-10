# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Just enough of the debug link (docs/spec/debuglink.md) to ask a running RadioFoundry radio what it is: VERSION (board,
git, codec=) and INFO_CHIP (the chip UID, to tell radios apart), and READ_MEM for the bootloader key (bootkey.py),
and HWOPT (3.25) for a hardware option an install learned (origversion.py). Only hwopt_set changes the radio.
Needs pyserial for a serial port; a radio in USB network mode answers over UDP (udp:ADDR) without it.
"""
import ipaddress
import os
import re
import socket
import struct
import subprocess
import sys
import time

VID, PID = 0x1FC9, 0x0094
NET_PID = 0x0096	# the network personality (CDC-NCM, docs/spec/usb-network.md)
UDP_PORT = 3334		# the serial protocols over UDP at the radio's address in network mode
INDIVIDUAL_NET = ipaddress.IPv4Network("12.0.0.0/8")	# the host's address is 12.<DMR ID>, the radio's that xor 1
SOF1, SOF2 = 0xA5, 0x5A
CMD_VERSION, CMD_INFO_CHIP, CMD_READ_MEM, CMD_HWOPT = 0x02, 0x0B, 0x0C, 0x21
CMD_GET_VIEW = 0x09
VIEW_CORE = 0	# the first section: state, channel
# The CJK table a build reports, its own section: in the core one these keys pushed the reply past its limit and were
# dropped (the radio answered truncated=1)
VIEW_CRASH = 21	# the crash log's record from before this start (docs/spec/debuglink.md section crash)
VIEW_CJK = 41
# Every section by its number (core/debuglink/debuglink.h's enum, and debuglink_view.c's names). A name reaches its
# section here, so a command can name the one it reads; a firmware older than a name leaves the key out of its answer
# rather than failing, since the radio answers the section it has
VIEW_SECTIONS = ["core", "channel", "dmr", "dmr_call", "dmr_stats", "hotspot", "link", "features", "dmr_data",
                 "storage", "dmr_ext", "dmr_data_stats", "roam", "aprs", "aprs_set", "dmr_ip", "net", "snmp", "usrp",
                 "sfr", "tasks", "crash", "watchdog", "reset", "air", "net_svc", "net_link", "cps", "board", "audio",
                 "t3", "t3_svc", "t3_roam", "voice_cap", "t3_msg", "t3_ra", "p25", "p25_trunk", "nxdn", "dstar", "ysf",
                 "cjk"]
HWOPT_LIST, HWOPT_SET = 0, 1


class LinkError(Exception):
    pass


def crc16(data, crc=0xFFFF):
    """CRC-16/CCITT-FALSE"""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame(cmd, seq, payload=b""):
    body = bytes([cmd, seq]) + struct.pack("<H", len(payload)) + payload
    return bytes([SOF1, SOF2]) + body + struct.pack("<H", crc16(body))


def parse_frames(buf):
    """Yield (cmd, seq, payload) for each complete, CRC-valid frame in buf (bytes)."""
    i = 0
    while i + 8 <= len(buf):
        if buf[i] != SOF1 or buf[i + 1] != SOF2:
            i += 1
            continue
        n = struct.unpack_from("<H", buf, i + 4)[0]
        end = i + 6 + n + 2
        if end > len(buf):
            return
        body = buf[i + 2:i + 6 + n]
        if struct.unpack_from("<H", buf, i + 6 + n)[0] == crc16(body):
            yield buf[i + 2], buf[i + 3], bytes(buf[i + 6:i + 6 + n])
            i = end
        else:
            i += 1


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def find_ports():
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    return [p.device for p in list_ports.comports() if p.vid == VID and p.pid == PID]


def windows_driver():
    """The driver Windows bound to the debug link device: its driver's service name ("WINUSB", "usbser", ...), or None
    when it cannot be asked (not Windows, no PowerShell, no device).

    This is what tells the two no-COM-port cases apart. A device with no driver at all shows a warning mark in Device
    Manager and is easy to spot. One bound to WinUSB looks perfectly healthy and has no COM port either: the radio is
    then answering USB through a driver that carries no serial stream, and the fix is to put the serial driver back, not
    to install one that "is missing".

    The service name is the one that answers this. The device's name does not: a radio that Windows bound WinUSB to is
    still called "MD-UV380" in Device Manager, which is why reading FriendlyName said "unknown" on the machine that
    reported it."""
    if not sys.platform.startswith("win"):
        return None
    ps = ("Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_%04X&PID_%04X*' } | "
          "ForEach-Object { $_.InstanceId + '|' + $_.Service + '|' + $_.FriendlyName }" % (VID, PID))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        parts = line.split("|", 2)
        service = (parts[1] if len(parts) > 1 else "").strip().lower()
        if service:
            return service			# winusb, usbser, or whatever else is bound
        # No service on the node: a composite parent, or a device whose driver comes from the child node below
        return "none"
    return None


def port_state():
    """Why there is no debug link port, in the terms a user can act on. Returns (ports, on_usb, driver):

    ports: the debug link's port names (empty when there is none).
    on_usb: None when it could not be asked, else whether a device with the debug link's USB ids is present. True with no
    port is the case worth separating: the radio is there and answering USB, and Windows bound no serial driver to it,
    so the tool sees nothing while the radio looks fine. False means there is no radio on the cable.
    driver: the driver Windows bound to it (windows_driver()), when that could be read.

    A terminal can only offer "no radio found", which is why a radio without its driver looked like an unplugged one. The
    window words the cases itself (flasher_gui/main.py)."""
    ports = find_ports() or []
    if ports:
        return ports, True, None
    try:
        import usb.core
        from . import dfu			# its backend() is the bundled libusb in a payload, pyusb's elsewhere
        present = bool(list(usb.core.find(find_all=True, idVendor=VID, idProduct=PID, backend=dfu.backend()) or []))
    except Exception:
        return [], None, None		# pyusb missing, or no libusb to ask with: say nothing rather than guess
    return [], present, windows_driver() if present else None


class UdpSerial:
    """The radio's serial byte stream over UDP (udp:ADDR[:PORT], a radio in USB network mode), shaped like the pyserial
    calls the tools make: read, write, reset_input_buffer, in_waiting, close."""

    def __init__(self, addr, timeout=0.05):
        host, _, port = addr.partition(":")
        self.addr = (socket.gethostbyname(host), int(port or UDP_PORT))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # The port sendto would take anyway, now: Windows refuses recvfrom on a socket not yet bound (WinError 10022),
        # and a link flushes its input before the first send
        self.sock.bind(("", 0))
        self.timeout = timeout
        self.pending = bytearray()
        self.port = "udp:%s:%d" % self.addr

    def _pull(self, wait):
        self.sock.settimeout(wait)
        try:
            while True:
                data, src = self.sock.recvfrom(2048)
                if src[0] == self.addr[0]:
                    self.pending += data
                self.sock.settimeout(0)
        except (socket.timeout, BlockingIOError, ConnectionResetError):
            pass    # ConnectionResetError: Windows reports an earlier datagram's ICMP port unreachable here

    def read(self, n=1):
        if not self.pending:
            self._pull(self.timeout)
        out = bytes(self.pending[:n])
        del self.pending[:n]
        return out

    def write(self, data):
        self.sock.sendto(bytes(data), self.addr)
        return len(data)

    @property
    def in_waiting(self):
        self._pull(0)
        return len(self.pending)

    def reset_input_buffer(self):
        self._pull(0)
        self.pending.clear()

    def flush(self):
        pass

    def close(self):
        self.sock.close()


def host_addresses():
    """The host's IPv4 addresses, from the system's own listing (no extra package): ip on Linux, ifconfig on macOS,
    ipconfig on Windows. Empty when none of them runs."""
    for cmd in (["ip", "-o", "-4", "addr", "show"], ["ifconfig"], ["ipconfig"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        if out:
            return sorted({ipaddress.IPv4Address(a) for a in re.findall(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])", out)
                           if all(int(x) < 256 for x in a.split("."))})
    return []


def network_adapter_addresses():
    """Linux: the host's addresses on adapters that are a RadioFoundry radio in network mode (USB 1FC9:0096), whatever
    their range (a fixed link anywhere). None where the system can't say which adapter is a radio."""
    out = []
    root = "/sys/class/net"
    if not os.path.isdir(root):
        return None
    for ifname in sorted(os.listdir(root)):
        dev = os.path.realpath(os.path.join(root, ifname, "device"))
        ids = []
        for f in ("idVendor", "idProduct"):
            try:
                ids.append(int(open(os.path.join(os.path.dirname(dev), f)).read(), 16))
            except (OSError, ValueError):
                break
        if ids != [VID, NET_PID]:
            continue
        try:
            text = subprocess.run(["ip", "-o", "-4", "addr", "show", "dev", ifname], capture_output=True, text=True,
                                  timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        out += [ipaddress.IPv4Address(a) for a in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", text)]
    return out


def radio_address_candidates(addresses=None, adapter=None):
    """Where a radio in network mode may be, from the host's side of the link (docs/spec/usb-network.md 3, 5.3): the
    host has 12.<DMR ID> and the radio that address xor 1; on a fixed link the host has the radio's address + 1.
    Nothing is sent to a network that isn't a radio's: where the system names the radio's adapter (Linux) only its
    addresses count, so a host without one gets no candidates; elsewhere only a 12.x address does, and a fixed link
    needs --port udp:ADDR."""
    if adapter is None:
        adapter = network_adapter_addresses()
    if adapter is None:     # the adapter can't be told from the others: the range only a radio's link has
        addresses = host_addresses() if addresses is None else addresses
        adapter, addresses = [], [a for a in addresses if a in INDIVIDUAL_NET]
    else:
        addresses = adapter
    out = []
    for a in addresses:
        c = ipaddress.IPv4Address(int(a) ^ 1) if a in INDIVIDUAL_NET else a - 1
        if c not in out:
            out.append(c)
    return out


def find_network_radios(candidates=None, timeout=0.4):
    """udp:ADDR for each radio in USB network mode that answers the debug link's VERSION"""
    found = []
    for ip in radio_address_candidates() if candidates is None else candidates:
        try:
            link = Link("udp:%s" % ip, timeout=timeout)
        except OSError:
            continue
        try:
            link.version()
            found.append("udp:%s" % ip)
        except (LinkError, OSError):
            pass
        finally:
            link.close()
    return found


class Link:
    def __init__(self, port, timeout=1.0):
        if str(port).startswith("udp:"):
            self.s = UdpSerial(port[4:])
        else:
            import serial
            self.s = serial.Serial(port, 115200, timeout=0.05)
            try:    # an FTDI cable passes received bytes on after 1 ms, not 16 (Linux only)
                self.s.set_low_latency_mode(True)
            except (AttributeError, NotImplementedError, OSError, ValueError):
                pass
        self.timeout = timeout
        self.seq = 0x40

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass

    def request(self, cmd, payload=b""):
        self.seq = (self.seq + 1) & 0xFF
        self.s.reset_input_buffer()
        self.s.write(frame(cmd, self.seq, payload))
        buf = bytearray()
        end = time.monotonic() + self.timeout
        while time.monotonic() < end:
            buf += self.s.read(1100)
            for rcmd, rseq, data in parse_frames(bytes(buf)):
                if rseq == self.seq and rcmd in (cmd | 0x80, 0xFF):
                    if not data or data[0] != 0:
                        raise LinkError("command 0x%02X: status %s" % (cmd, data[0] if data else "?"))
                    return data[1:]
        raise LinkError("no answer to command 0x%02X" % cmd)

    def version(self):
        return parse_kv(self.request(CMD_VERSION).decode("ascii", "replace"))

    def view(self, section=VIEW_CORE):
        """One section of the radio's view as a dict (debuglink_view_section): its number or its name; a list of names
        merges their keys, the later section winning. request() hands back the payload with the status byte already
        stripped, so what is left of the 6-byte reply header is the radio's clock (4) and the next section (1); the
        key=value lines follow."""
        if isinstance(section, (list, tuple)):
            out = {}
            for s in section:
                for k, v in self.view(s).items():
                    out[k] = v
            return out
        if isinstance(section, str):
            if section not in VIEW_SECTIONS:
                raise LinkError("no view section named %s" % section)
            section = VIEW_SECTIONS.index(section)
        r = self.request(CMD_GET_VIEW, bytes([section]))
        if len(r) < 5:
            raise LinkError("the radio refused section %d of its view" % section)
        out = parse_kv(r[5:].decode("ascii", "replace"))
        out.pop("section", None)
        return out

    def font_table(self):
        """The CJK table a build reports in its cjk view: {glyphs, in_flash, addr, index_hash}, {} when it has none.
        A firmware built with CONFIG_CJK_GLYPHS says which table its index is, so a font written from another run is
        told apart."""
        v = self.view(VIEW_CJK)
        if "font.glyphs" not in v:
            return {}
        out = {"glyphs": int(v["font.glyphs"]), "in_flash": v.get("font.in_flash") == "1"}
        if out["in_flash"]:
            out["addr"] = int(v["font.addr"], 0)
            out["index_hash"] = int(v["font.index_hash"], 0)
        return out

    def read_mem(self, addr, size):
        """READ_MEM in 1000-byte pieces (internal flash, the stock bootloader included)."""
        out = bytearray()
        while len(out) < size:
            n = min(1000, size - len(out))
            r = self.request(CMD_READ_MEM, struct.pack("<IH", addr + len(out), n))
            if len(r) != 4 + n or struct.unpack_from("<I", r)[0] != addr + len(out):
                raise LinkError("READ_MEM answer doesn't match 0x%08X" % (addr + len(out)))
            out += r[4:]
        return bytes(out)

    def hwopts(self):
        """The board's hardware options: [{name, value (-1: none stored), restart, choices, state}]; state ok, ask
        (transmit waits for a person to set it), restart or hidden (the board detected it). A firmware without the
        state key: ask while nothing is stored, else ok."""
        kv = parse_kv(self.request(CMD_HWOPT, bytes([HWOPT_LIST])).decode("ascii", "replace"))
        out = []
        for i in range(int(kv.get("hwopt.count", "0"))):
            value = int(kv.get("hwopt.%d.value" % i, "-1"))
            out.append({"name": kv.get("hwopt.%d.name" % i, ""), "value": value,
                        "restart": kv.get("hwopt.%d.restart" % i) == "1",
                        "choices": kv.get("hwopt.%d.choices" % i, "").split("|"),
                        "state": kv.get("hwopt.%d.state" % i) or ("ask" if value < 0 else "ok")})
        return out

    def hwopt_set(self, option, choice):
        """Store a choice; LinkError when the radio refuses it (status 7: transmitting, or the board can't store it)."""
        self.request(CMD_HWOPT, bytes([HWOPT_SET, option, choice]))

    def chip_uid(self):
        """The 96-bit chip UID as hex, or None (INFO_CHIP: idcode u32, flash_kb u16, uid 12 bytes, ...)."""
        try:
            r = self.request(CMD_INFO_CHIP)
        except LinkError:
            return None
        return r[6:18].hex() if len(r) >= 18 else None


def probe(port=None, log=None):
    """Ask a running RadioFoundry radio for its identity. Returns a dict (board, git, codec, features, uid, port) or None when
    no radio answers. Never raises for a missing radio or a missing pyserial."""
    ports = [port] if port else find_ports()
    if not port and not ports:
        ports = find_network_radios()	# a radio in USB network mode answers over UDP
    if not ports:
        return None
    for p in ports:
        try:
            link = Link(p)
        except Exception as e:
            if log:
                log("could not open %s: %s" % (p, e))
            continue
        try:
            v = link.version()
            uid = link.chip_uid()
        except (LinkError, OSError) as e:
            if log:
                log("%s: no debug link answer (%s)" % (p, e))
            continue
        finally:
            link.close()
        return {"port": p, "board": v.get("board"), "git": v.get("git"), "codec": v.get("codec"),
                "features": v.get("features", ""), "uid": uid}
    return None
