"""小柿子模块的局域网 AVTransport 请求。"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import re
from xml.etree import ElementTree as ET

SERVICE = "urn:schemas-upnp-org:service:AVTransport:1"
PORT = 49236
NETWORKS = [ipaddress.ip_network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def _request(show: str, target: int) -> tuple[str, dict]:
    if not show or not 0 <= target <= 1000:
        raise ValueError("invalid request")
    action = "Seek" if target else "GetMediaInfo"
    xml = "<InstanceID>0</InstanceID>"
    if target:
        xml += f"<Unit>TRACK_NR</Unit><Target>{target}</Target>"
    body = (
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
        f'<u:{action} xmlns:u="{SERVICE}">{xml}</u:{action}></s:Body></s:Envelope>'
    )
    headers = {
        "Content-Type": "text/xml; charset=utf-8",
        "SOAPAction": f'"{SERVICE}#{action}"',
        "X-HanCast-Series": hashlib.sha256(show.encode("utf-8")).hexdigest(),
    }
    return body, headers


def _decode(data: bytes, target: int) -> dict:
    if len(data) > 4096 or b"<!" in data:
        return {}
    doc = ET.fromstring(data)
    response = "SeekResponse" if target else "GetMediaInfoResponse"
    item = doc.find(f"./{{http://schemas.xmlsoap.org/soap/envelope/}}Body/{{{SERVICE}}}{response}")
    if item is None:
        return {}
    if target:
        return {"selected": target}
    count = item.findtext("NrTracks", "")
    return {"count": int(count)} if re.fullmatch(r"[1-9][0-9]{0,2}|1000", count) else {}


def control(host: str, show: str, target: int) -> dict:
    """向同一局域网内的小柿子模块发起一次安全的选集请求。"""
    ip = ipaddress.IPv4Address(host)
    if not any(ip in network for network in NETWORKS):
        return {}
    body, headers = _request(show, target)
    conn = http.client.HTTPConnection(host, PORT, timeout=7 if target else 2.5)
    try:
        conn.request("POST", "/avtransport", body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            return {"screen": False} if response.status == 500 else {}
        return _decode(response.read(4097), target)
    finally:
        conn.close()
