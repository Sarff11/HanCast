"""只连接用户指定的局域网手机。请求仅包含剧名摘要和目标集数。"""
import hashlib
import http.client
import ipaddress
import json
import re
import sys
from xml.etree import ElementTree as ET

SERVICE = 'urn:schemas-upnp-org:service:AVTransport:1'
PORT = 49236
NETWORKS = [ipaddress.ip_network(s) for s in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]


def make_request(show, target):
    if not show or not 0 <= target <= 1000:
        raise ValueError('invalid request')
    action = 'Seek' if target else 'GetMediaInfo'
    xml = '<InstanceID>0</InstanceID>'
    if target:
        xml += f'<Unit>TRACK_NR</Unit><Target>{target}</Target>'
    body = ('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
            f'<u:{action} xmlns:u="{SERVICE}">{xml}</u:{action}></s:Body></s:Envelope>')
    headers = {'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': f'"{SERVICE}#{action}"',
               'X-HanCast-Series': hashlib.sha256(show.encode('utf8')).hexdigest()}
    return body, headers


def decode(data, target):
    if len(data) > 4096 or b'<!' in data:
        return {}
    doc = ET.fromstring(data)
    response = 'SeekResponse' if target else 'GetMediaInfoResponse'
    item = doc.find(f'./{{http://schemas.xmlsoap.org/soap/envelope/}}Body/{{{SERVICE}}}{response}')
    if item is None:
        return {}
    if target:
        return {'selected': target}
    count = item.findtext('NrTracks', '')
    if re.fullmatch(r'[1-9][0-9]{0,2}|1000', count):
        return {'count': int(count)}
    return {}


def control(host, show, target):
    ip = ipaddress.IPv4Address(host)
    if not any(ip in n for n in NETWORKS):
        return {}
    body, headers = make_request(show, target)
    conn = http.client.HTTPConnection(host, PORT, timeout=7 if target else 2.5)
    try:
        conn.request('POST', '/avtransport', body=body, headers=headers)
        res = conn.getresponse()
        if res.status != 200:
            return {'screen': False} if res.status == 500 else {}
        return decode(res.read(4097), target)
    finally:
        conn.close()


if __name__ == '__main__':
    try:
        host, show, number = sys.argv[1:]
        print(json.dumps(control(host, show, int(number))))
    except (ValueError, OSError, http.client.HTTPException, ET.ParseError):
        print('{}')
