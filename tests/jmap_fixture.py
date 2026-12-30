"""Loopback HTTPS fixture for the NS8 Robot test. Never deploy as a provider."""

import json
import ssl
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ADMIN = None
KEY = "fixture-only-admin-key"


class Handler(BaseHTTPRequestHandler):
    def reply(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        if self.path != "/jmap/session":
            self.send_error(404)
        elif not self.headers.get("Authorization"):
            self.reply({"capabilities": {"urn:ietf:params:jmap:core": {}}})
        elif self.headers["Authorization"] != "Bearer " + KEY:
            self.send_error(401)
        else:
            self.reply({
                "capabilities": {"urn:inbuxa:jmap": {}},
                "primaryAccounts": {"urn:inbuxa:jmap": "fixture"},
            })

    def do_OPTIONS(self):
        self.send_response(204)
        if ADMIN and self.headers.get("Origin") == ADMIN:
            self.send_header("Access-Control-Allow-Origin", ADMIN)
        self.end_headers()

    def do_POST(self):
        global ADMIN
        if self.path != "/jmap/" or self.headers.get("Authorization") != "Bearer " + KEY:
            self.send_error(401)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        (method, args, call_id), = body["methodCalls"]
        if method == "inbuxa:FrontEnds/get":
            result = {"list": [{"id": "singleton", "adminUrl": ADMIN}]}
        elif method == "inbuxa:FrontEnds/set":
            ADMIN = args["update"]["singleton"]["adminUrl"]
            result = {"updated": {"singleton": None}}
        else:
            method, result = "error", {"type": "unknownMethod"}
        self.reply({"methodResponses": [[method, result, call_id]]})


workdir = Path(sys.argv[1])
server = HTTPServer(("127.0.0.1", 0), Handler)
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain(workdir / "fixture.crt", workdir / "fixture.key")
server.socket = tls.wrap_socket(server.socket, server_side=True)
(workdir / "port").write_text(str(server.server_port))
server.serve_forever()
