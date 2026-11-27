"""ONVIF WS-Discovery UDP multicast probe on the local LAN (no Flask imports)."""

import re
import socket
import uuid
from typing import Any

WS_DISCOVERY_ADDR = ("239.255.255.250", 3702)


def discover_onvif_cameras(timeout_seconds: float = 2.0) -> list[dict[str, Any]]:
    """Send a WS-Discovery Probe for ONVIF NetworkVideoTransmitter devices on the LAN."""
    msg_id = f"urn:uuid:{uuid.uuid4()}"
    probe_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        "<e:Header>"
        f"<w:MessageID>{msg_id}</w:MessageID>"
        "<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
        "<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>"
        "</e:Header>"
        "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>"
        "</e:Envelope>"
    ).encode("utf-8")

    discovered: list[dict[str, Any]] = []
    seen_ips: set[str] = set()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.settimeout(timeout_seconds)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.sendto(probe_xml, WS_DISCOVERY_ADDR)

        while True:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            ip = addr[0]
            if ip in seen_ips:
                continue
            seen_ips.add(ip)
            text = data.decode("utf-8", errors="ignore")
            xaddrs_match = re.search(r"<[^:>]*:?XAddrs>([^<]+)</[^:>]*:?XAddrs>", text)
            xaddrs = xaddrs_match.group(1).strip().split() if xaddrs_match else []
            discovered.append({"ip": ip, "xaddrs": xaddrs})
    except OSError:
        return []
    finally:
        sock.close()

    return discovered
