"""A mail server for tests: accepts every message on 127.0.0.1 and keeps it. Nothing is delivered anywhere."""

import socketserver
import threading
from email import message_from_bytes
from email.policy import default


class FakeMail:
    def __init__(self) -> None:
        self.messages: list = []  # EmailMessage objects, with the real recipients in .rcpt
        self.refuse = False
        mail = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                def say(text: str) -> None:
                    self.wfile.write(text.encode() + b"\r\n")

                rcpt: list[str] = []
                say("220 test")
                while line := self.rfile.readline():
                    word = line.decode("utf-8", "replace").strip()
                    verb = word[:4].upper()
                    if verb == "DATA":
                        say("354 go on")
                        data = b""
                        while (part := self.rfile.readline()) not in (b".\r\n", b""):
                            data += part[1:] if part.startswith(b"..") else part
                        msg = message_from_bytes(data, policy=default)
                        msg.rcpt = rcpt
                        mail.messages.append(msg)
                        say("250 kept")
                    elif verb == "RCPT":
                        if mail.refuse:
                            say("550 no such person")
                        else:
                            rcpt.append(word.split(":", 1)[1].strip().strip("<>"))
                            say("250 ok")
                    elif verb == "QUIT":
                        say("221 bye")
                        return
                    else:
                        say("250 ok")

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def settings(self) -> dict:
        return {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": self.port, "SMTP_SECURITY": "none", "SMTP_USERNAME": "",
                "SMTP_FROM": "CamTrack <hello@camtrack.example>"}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
