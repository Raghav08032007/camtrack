"""Test-only fake RTSP and ONVIF servers on localhost (protocol behaviour, no video)."""

from __future__ import annotations

import base64
import hashlib
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeRtspServer:
    """Answers OPTIONS/DESCRIBE. Requires Digest auth when `user` is set; serves only `paths`."""

    def __init__(self, user: str = "admin", password: str = "s3cret", paths: tuple[str, ...] = ("/Streaming/Channels/101",),
                 server_header: str = "Hikvision-Webs", auth_failure_pause: float = 0.0) -> None:
        self.user, self.password, self.paths, self.server_header = user, password, set(paths), server_header
        self.auth_failure_pause = auth_failure_pause  # like MediaMTX (2 s) and cameras that slow down password guessing
        self.realm, self.nonce = "IP Camera", "abc123nonce"
        self.auth_attempts = 0
        self.failed_auth_attempts = 0
        self.requests: list[str] = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self._stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def close(self) -> None:
        self._stop = True
        self.sock.close()

    def _serve(self) -> None:
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _expected(self, method: str, uri: str) -> str:
        ha1 = hashlib.md5(f"{self.user}:{self.realm}:{self.password}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{uri}".encode()).hexdigest()
        return hashlib.md5(f"{ha1}:{self.nonce}:{ha2}".encode()).hexdigest()

    def _handle(self, conn: socket.socket) -> None:
        conn.settimeout(3)
        buf = b""
        try:
            while True:
                while b"\r\n\r\n" not in buf:
                    chunk = conn.recv(4096)
                    if not chunk:
                        return
                    buf += chunk
                raw, buf = buf.split(b"\r\n\r\n", 1)
                text = raw.decode()
                self.requests.append(text)
                first = text.split("\r\n")[0]
                method, uri, _ = first.split(" ")
                cseq = re.search(r"CSeq:\s*(\d+)", text).group(1)
                path = re.sub(r"^rtsp://[^/]+", "", uri) or "/"
                auth = re.search(r"Authorization:\s*(.+)", text)
                status = "200 OK"
                extra = ""
                if method == "DESCRIBE":
                    if self.user and not auth:
                        status = "401 Unauthorized"
                        extra = f'WWW-Authenticate: Digest realm="{self.realm}", nonce="{self.nonce}"\r\n'
                    elif self.user:
                        self.auth_attempts += 1
                        resp = re.search(r'response="([0-9a-f]+)"', auth.group(1))
                        auri = re.search(r'uri="([^"]+)"', auth.group(1))
                        uname = re.search(r'username="([^"]+)"', auth.group(1))
                        ok = resp and auri and uname and uname.group(1) == self.user and resp.group(1) == self._expected(method, auri.group(1))
                        if not ok:
                            self.failed_auth_attempts += 1
                            time.sleep(self.auth_failure_pause)
                            status = "401 Unauthorized"
                            extra = f'WWW-Authenticate: Digest realm="{self.realm}", nonce="{self.nonce}"\r\n'
                        elif path not in self.paths:
                            status = "404 Not Found"
                    elif path not in self.paths:
                        status = "404 Not Found"
                conn.sendall(f"RTSP/1.0 {status}\r\nCSeq: {cseq}\r\nServer: {self.server_header}\r\n{extra}\r\n".encode())
        except (OSError, ValueError, AttributeError):
            return
        finally:
            conn.close()


class FakeOnvifCamera:
    """ONVIF device+media service checking WS-Security PasswordDigest."""

    def __init__(self, user: str, password: str, rtsp_port: int, stream_path: str = "/Streaming/Channels/101",
                 manufacturer: str = "HIKVISION", recorder_paths: tuple[str, ...] = (), port: int = 0) -> None:
        """`recorder_paths`: act as a recorder with one camera per path. Each camera's sub stream is its path + "/sub"
        and is smaller than the one before, so picking "the smallest profile" overall gives the wrong camera."""
        outer = self
        self.recorder_paths = recorder_paths
        self.user, self.password, self.rtsp_port, self.stream_path, self.manufacturer = user, password, rtsp_port, stream_path, manufacturer
        self.calls: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                op = re.search(r"<s:Body><(\w+)", body).group(1)
                outer.calls.append(op)
                if op != "GetSystemDateAndTime" and not outer._auth_ok(body):
                    self._send(400, '<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>ter:NotAuthorized</s:Value></s:Subcode></s:Code></s:Fault>')
                    return
                port = self.server.server_address[1]
                replies = {
                    "GetSystemDateAndTime": "<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:UTCDateTime>"
                        "<tt:Time><tt:Hour>10</tt:Hour><tt:Minute>0</tt:Minute><tt:Second>0</tt:Second></tt:Time>"
                        "<tt:Date><tt:Year>2026</tt:Year><tt:Month>12</tt:Month><tt:Day>23</tt:Day></tt:Date>"
                        "</tt:UTCDateTime></tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>",
                    "GetDeviceInformation": f"<tds:GetDeviceInformationResponse><tds:Manufacturer>{outer.manufacturer}</tds:Manufacturer>"
                        "<tds:Model>DS-2CD1023</tds:Model><tds:FirmwareVersion>V5.7</tds:FirmwareVersion>"
                        "<tds:SerialNumber>SN1</tds:SerialNumber><tds:HardwareId>88</tds:HardwareId></tds:GetDeviceInformationResponse>",
                    "GetCapabilities": f"<tds:GetCapabilitiesResponse><tds:Capabilities><tt:Media><tt:XAddr>http://10.9.9.9:{port}/onvif/Media</tt:XAddr>"
                        "</tt:Media></tds:Capabilities></tds:GetCapabilitiesResponse>",
                    "GetProfiles": '<trt:GetProfilesResponse><trt:Profiles token="Profile_1"><tt:Name>main</tt:Name><tt:VideoEncoderConfiguration>'
                        "<tt:Resolution><tt:Width>1920</tt:Width><tt:Height>1080</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>"
                        '<trt:Profiles token="Profile_2"><tt:Name>sub</tt:Name><tt:VideoEncoderConfiguration>'
                        "<tt:Resolution><tt:Width>640</tt:Width><tt:Height>360</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>"
                        "</trt:GetProfilesResponse>",
                    "GetStreamUri": f"<trt:GetStreamUriResponse><trt:MediaUri><tt:Uri>rtsp://10.9.9.9:{outer.rtsp_port}{outer.stream_path}</tt:Uri>"
                        "</trt:MediaUri></trt:GetStreamUriResponse>",
                }
                if outer.recorder_paths:
                    if op == "GetProfiles":
                        self._send(200, "<trt:GetProfilesResponse>" + "".join(
                            f'<trt:Profiles token="P{n}{kind}"><tt:Name>Cam{n}</tt:Name><tt:VideoSourceConfiguration token="VSC{n}">'
                            f"<tt:SourceToken>VS{n}</tt:SourceToken></tt:VideoSourceConfiguration><tt:VideoEncoderConfiguration>"
                            f"<tt:Resolution><tt:Width>{w}</tt:Width><tt:Height>{w // 2}</tt:Height></tt:Resolution>"
                            "</tt:VideoEncoderConfiguration></trt:Profiles>"
                            for n in range(1, len(outer.recorder_paths) + 1)
                            for kind, w in (("main", 1000 + 100 * n), ("sub", 700 - 100 * n))) + "</trt:GetProfilesResponse>")
                        return
                    if op == "GetStreamUri":
                        n, kind = re.search(r"<ProfileToken>P(\d+)(main|sub)<", body).groups()
                        path = outer.recorder_paths[int(n) - 1] + ("/sub" if kind == "sub" else "")
                        self._send(200, f"<trt:GetStreamUriResponse><trt:MediaUri><tt:Uri>rtsp://10.9.9.9:{outer.rtsp_port}"
                                        f"{path.replace('&', '&amp;')}</tt:Uri></trt:MediaUri></trt:GetStreamUriResponse>")
                        return
                self._send(200, replies[op])

            def _send(self, code, inner):
                data = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
                        'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
                        'xmlns:tt="http://www.onvif.org/ver10/schema" xmlns:ter="http://www.onvif.org/ver10/error">'
                        f"<s:Body>{inner}</s:Body></s:Envelope>").encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/soap+xml")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.httpd.server_address[1]
        self.xaddr = f"http://127.0.0.1:{self.port}/onvif/device_service"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def _auth_ok(self, body: str) -> bool:
        user = re.search(r"<wsse:Username>([^<]*)<", body)
        pw = re.search(r"#PasswordDigest\">([^<]*)<", body)
        nonce = re.search(r"Base64Binary\">([^<]*)<", body)
        created = re.search(r"<wsu:Created>([^<]*)<", body)
        if not (user and pw and nonce and created) or user.group(1) != self.user:
            return False
        expected = base64.b64encode(hashlib.sha1(base64.b64decode(nonce.group(1)) + created.group(1).encode() + self.password.encode()).digest()).decode()
        return expected == pw.group(1)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
