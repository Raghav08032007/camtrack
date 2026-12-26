"""LAN camera discovery run by the edge agent: ONVIF WS-Discovery + RTSP port scan + ARP (MAC).

Nothing here sends credentials. Results list each device with IP, MAC, ONVIF id
and a brand hint taken from ONVIF scopes or the RTSP `Server` header.
"""

from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional
from urllib.parse import unquote

from edge_core.rtsp_client import rtsp_request
from edge_core.rtsp_library import match_brand

WS_DISCOVERY_ADDR = ("239.255.255.250", 3702)
RTSP_PORTS = (554, 8554)
SADP_ADDR = ("239.255.255.250", 37020)


def _probe_xml() -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        f"<e:Header><w:MessageID>urn:uuid:{uuid.uuid4()}</w:MessageID>"
        "<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
        "<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
        "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>"
    ).encode()


def parse_probe_match(text: str) -> dict[str, Any]:
    """Extract ONVIF id, XAddrs and scope hints from a WS-Discovery ProbeMatch."""
    def tag(name: str) -> str:
        m = re.search(rf"<(?:[\w-]+:)?{name}\b[^>]*>([^<]+)</(?:[\w-]+:)?{name}>", text)
        return m.group(1).strip() if m else ""

    addr_block = re.search(r"<(?:[\w-]+:)?EndpointReference\b.*?</(?:[\w-]+:)?EndpointReference>", text, re.S)
    onvif_id = ""
    if addr_block:
        m = re.search(r"<(?:[\w-]+:)?Address>([^<]+)</", addr_block.group(0))
        onvif_id = m.group(1).strip() if m else ""
    scopes = tag("Scopes").split()
    hints: dict[str, str] = {}
    for s in scopes:
        m = re.match(r"onvif://www\.onvif\.org/(name|hardware|mac)/(.+)", s)
        if m:
            hints[m.group(1)] = unquote(m.group(2)).replace("_", " ")
    return {"onvif_id": onvif_id, "xaddrs": tag("XAddrs").split(), "scope_name": hints.get("name", ""),
            "scope_hardware": hints.get("hardware", ""), "scope_mac": hints.get("mac", "")}


def ws_discover(timeout: float = 3.0) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.settimeout(timeout)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.sendto(_probe_xml(), WS_DISCOVERY_ADDR)
        while True:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            info = parse_probe_match(data.decode("utf-8", errors="ignore"))
            info["ip"] = addr[0]
            found.setdefault(addr[0], info)
    except OSError:
        pass
    finally:
        sock.close()
    return list(found.values())


def _sadp_probe() -> bytes:
    return (f'<?xml version="1.0" encoding="utf-8"?><Probe><Uuid>{str(uuid.uuid4()).upper()}</Uuid>'
            "<Types>inquiry</Types></Probe>").encode()


def parse_sadp_reply(text: str) -> Optional[dict[str, Any]]:
    """Parse a Hikvision SADP ProbeMatch (model, IP, MAC, ports, channel counts). The serial number is not kept."""
    if "<ProbeMatch" not in text:
        return None

    def tag(name: str) -> str:
        m = re.search(rf"<{name}>([^<]*)</{name}>", text)
        return m.group(1).strip() if m else ""

    def num(name: str) -> int:
        v = tag(name)
        return int(v) if v.isdigit() else 0

    ip = tag("IPv4Address")
    if not ip:
        return None
    mac = tag("MAC")
    return {"ip": ip, "model": tag("DeviceDescription"), "mac": normalize_mac(mac) if _MAC_RE.fullmatch(mac) else None,
            "http_port": num("HttpPort") or None, "command_port": num("CommandPort") or None,
            "analog_channels": num("AnalogChannelNum"), "ip_channels": num("DigitalChannelNum"),
            "firmware": tag("SoftwareVersion"), "activated": tag("Activated").lower() == "true"}


def sadp_discover(timeout: float = 3.0, iface_ip: Optional[str] = None) -> list[dict[str, Any]]:
    """Hikvision SADP discovery (UDP multicast 239.255.255.250:37020), read-only.

    SADP is not publicly documented by Hikvision (format as used by Hikvision's SADP tool). CamTrack uses it only
    to list devices with model and channel count, never to log in or change settings. No reply = no harm."""
    found: dict[str, dict[str, Any]] = {}
    iface_ip = iface_ip or primary_ipv4()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.bind((iface_ip or "", 0))
        if iface_ip:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface_ip))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.settimeout(0.5)
        for _ in range(2):  # UDP: send twice
            sock.sendto(_sadp_probe(), SADP_ADDR)
        import time as _time

        end = _time.monotonic() + timeout
        while _time.monotonic() < end:
            try:
                data, _addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            info = parse_sadp_reply(data.decode("utf-8", errors="ignore"))
            if info:
                found.setdefault(info["ip"], info)
    except OSError:
        pass
    finally:
        sock.close()
    return list(found.values())


def primary_ipv4() -> Optional[str]:
    """LAN IP of the default route (UDP connect sends no packet)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


def _open_ports(targets: list[tuple[str, int]], timeout: float, workers: int) -> dict[str, list[int]]:
    def check(target: tuple[str, int]) -> Optional[tuple[str, int]]:
        try:
            with socket.create_connection(target, timeout=timeout):
                return target
        except OSError:
            return None

    open_ports: dict[str, list[int]] = {}
    if not targets:
        return open_ports
    with ThreadPoolExecutor(max_workers=min(workers, len(targets))) as pool:
        for hit in pool.map(check, targets):
            if hit:
                open_ports.setdefault(hit[0], []).append(hit[1])
    return open_ports


def scan_rtsp_ports(network: str, ports: tuple[int, ...] = RTSP_PORTS, timeout: float = 1.0, workers: int = 128,
                    slow_timeout: float = 2.5) -> dict[str, list[int]]:
    """TCP-connect scan of RTSP ports. Limited to private /22 or smaller networks.

    Pass 1 checks every address quickly. Pass 2 re-checks, with a longer wait, the hosts that answered ARP during
    pass 1 but showed no open port: a real Hikvision DVR took longer than 0.8 s to accept during a parallel scan."""
    net = ipaddress.ip_network(network, strict=False)
    if not net.is_private or net.num_addresses > 1024:
        raise ValueError("Only private networks of /22 or smaller are scanned")
    hosts = [str(h) for h in net.hosts()]
    open_ports = _open_ports([(h, p) for h in hosts for p in ports], timeout, workers)
    if slow_timeout and slow_timeout > timeout:
        alive = set(read_arp_table()) & set(hosts)
        retry = [(h, p) for h in sorted(alive - set(open_ports)) for p in ports]
        for ip, plist in _open_ports(retry, slow_timeout, workers).items():
            open_ports.setdefault(ip, []).extend(plist)
    return open_ports


_MAC_RE = re.compile(r"([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})")


def parse_arp_output(text: str) -> dict[str, str]:
    """Parse `arp -a` (Windows/macOS/Linux) or `ip neigh` output into {ip: mac}."""
    table: dict[str, str] = {}
    for line in text.splitlines():
        ip_m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
        mac_m = _MAC_RE.search(line)
        if ip_m and mac_m:
            mac = normalize_mac(mac_m.group(1))
            if mac not in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00") and not mac.startswith("01:00:5e"):
                table[ip_m.group(1)] = mac
    return table


def normalize_mac(mac: str) -> str:
    return mac.replace("-", ":").lower()


def read_arp_table() -> dict[str, str]:
    cmds = [["arp", "-a"]] if platform.system() == "Windows" else [["ip", "neigh"], ["arp", "-an"]]
    for cmd in cmds:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        table = parse_arp_output(out)
        if table:
            return table
    return {}


def _blank_device(ip: str) -> dict[str, Any]:
    return {"ip": ip, "onvif_id": None, "onvif_xaddrs": [], "name": "", "model_hint": "", "rtsp_ports": [], "mac": None,
            "channels_hint": None, "found_by": []}


def discover_devices(network: Optional[str] = None, onvif_timeout: float = 3.0, scan: bool = True,
                     sadp: bool = True) -> dict[str, Any]:
    """Merge ONVIF WS-Discovery, Hikvision SADP, RTSP port scan and ARP into one list keyed by IP."""
    local_ip = primary_ipv4()
    network = network or (f"{local_ip}/24" if local_ip else None)
    with ThreadPoolExecutor(max_workers=3) as pool:
        onvif_f = pool.submit(ws_discover, onvif_timeout)
        sadp_f = pool.submit(sadp_discover, onvif_timeout, local_ip) if sadp else None
        scan_f = pool.submit(scan_rtsp_ports, network) if (scan and network) else None
        onvif = onvif_f.result()
        hik = sadp_f.result() if sadp_f else []
        ports = scan_f.result() if scan_f else {}
    arp = read_arp_table()

    devices: dict[str, dict[str, Any]] = {}
    for d in onvif:
        dev = devices.setdefault(d["ip"], _blank_device(d["ip"]))
        dev.update({"onvif_id": d["onvif_id"], "onvif_xaddrs": d["xaddrs"], "name": d["scope_name"],
                    "model_hint": d["scope_hardware"],
                    "mac": normalize_mac(d["scope_mac"]) if _MAC_RE.fullmatch(d["scope_mac"] or "") else None})
        dev["found_by"].append("onvif")
    for d in hik:
        dev = devices.setdefault(d["ip"], _blank_device(d["ip"]))
        dev["name"] = dev["name"] or d["model"]
        dev["model_hint"] = f"Hikvision {d['model']}".strip()
        dev["mac"] = dev["mac"] or d["mac"]
        # analog channels are 1..N on Hikvision DVRs; IP-channel numbering varies, so only analog ones are hinted
        dev["channels_hint"] = d["analog_channels"] or None
        dev["sadp"] = {k: d[k] for k in ("analog_channels", "ip_channels", "http_port", "firmware", "activated")}
        dev["found_by"].append("sadp")
    for ip, plist in ports.items():
        dev = devices.setdefault(ip, _blank_device(ip))
        dev["rtsp_ports"] = sorted(set(plist))
        dev["found_by"].append("rtsp_scan")
    for dev in devices.values():  # a recorder seen by ONVIF/SADP but missed by the scan: check 554 patiently
        if not dev["rtsp_ports"] and ("sadp" in dev["found_by"] or "onvif" in dev["found_by"]):
            dev["rtsp_ports"] = sorted(_open_ports([(dev["ip"], p) for p in RTSP_PORTS], 2.5, 2).get(dev["ip"], []))

    for dev in devices.values():
        dev["mac"] = dev.get("mac") or arp.get(dev["ip"])
        server = ""
        if dev["rtsp_ports"]:
            r = rtsp_request(f"rtsp://{dev['ip']}:{dev['rtsp_ports'][0]}/", method="OPTIONS", timeout=1.5)
            server = r.server
        dev["rtsp_server"] = server
        hint = " ".join(x for x in (dev["name"], dev["model_hint"], server) if x)
        brand = match_brand(hint)
        dev["brand"] = brand["id"] if brand else None
        dev["brand_name"] = brand["name"] if brand else None
    return {"network": network, "local_ip": local_ip, "devices": sorted(devices.values(), key=lambda d: ipaddress.ip_address(d["ip"]))}


def find_device(devices: list[dict[str, Any]], mac: Optional[str] = None, onvif_id: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Re-find a camera after a DHCP IP change by MAC or ONVIF id."""
    for d in devices:
        if onvif_id and d.get("onvif_id") == onvif_id:
            return d
        if mac and d.get("mac") and normalize_mac(d["mac"]) == normalize_mac(mac):
            return d
    return None
