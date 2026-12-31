"""Inbuxa JMAP session validation and front-end registration."""

import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from inbuxa_admin_conf import ConfigError

SESSION = "/jmap/session"
CORE = "urn:ietf:params:jmap:core"
INBUXA = "urn:inbuxa:jmap"
REGISTRY = "urn:inbuxa:jmap:registry"
MAX_RESPONSE = 2**20


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


class JmapError(ConfigError):
    def __init__(self, code):
        super().__init__("server_url", code)


class Client:
    def __init__(self, url, *, api_key="", recovery_admin=""):
        self.url = url
        self.authorization = ""
        if api_key or recovery_admin:
            if not url.startswith("https://"):
                raise JmapError("credentials_require_https")
            self.authorization = (
                "Bearer " + api_key if api_key else
                "Basic " + base64.b64encode(recovery_admin.encode()).decode()
            )

    def request(self, path, *, method="GET", body=None, headers=None):
        headers = dict(headers or {})
        if self.authorization:
            headers["Authorization"] = self.authorization
        if body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        try:
            with HTTP.open(Request(self.url + path, body, headers, method=method), timeout=8) as response:
                if method == "OPTIONS":
                    return response.headers
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise ValueError
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise ValueError
                return payload
        except HTTPError as error:
            error.close()
            if error.code in (401, 403):
                raise JmapError("server_auth_required" if not self.authorization else "credential_refused") from None
            raise JmapError("server_request_failed") from None
        except (OSError, ValueError, RecursionError):
            raise JmapError("server_request_failed") from None

    def session(self, *, require_inbuxa=True):
        session = self.request(SESSION)
        capabilities = session.get("capabilities")
        if not isinstance(capabilities, dict):
            raise JmapError("invalid_jmap_response")
        if INBUXA not in capabilities:
            if require_inbuxa:
                raise JmapError("not_inbuxa")
            if CORE not in capabilities:
                raise JmapError("invalid_jmap_response")
        return session

    def account(self):
        session = self.session()
        primary = session.get("primaryAccounts", {})
        if not isinstance(primary, dict):
            raise JmapError("invalid_jmap_response")
        accounts = session.get("accounts")
        fallback = next(iter(accounts), "") if isinstance(accounts, dict) else ""
        account = primary.get(INBUXA) or primary.get(CORE) or next(iter(primary.values()), "") or fallback
        if not isinstance(account, str) or not account:
            raise JmapError("no_account")
        return account

    def call(self, name, args, capability=INBUXA):
        result = self.request("/jmap/", method="POST", body={
            "using": [CORE, capability], "methodCalls": [[name, args, "0"]],
        })
        calls = result.get("methodResponses")
        if (not isinstance(calls, list) or len(calls) != 1
                or not isinstance(calls[0], list) or len(calls[0]) != 3):
            raise JmapError("invalid_jmap_response")
        method, output, call_id = calls[0]
        if call_id != "0" or not isinstance(output, dict):
            raise JmapError("invalid_jmap_response")
        if method == "error":
            if output.get("type") == "unknownMethod":
                raise JmapError("method_unavailable")
            raise JmapError("operation_refused")
        if method != name:
            raise JmapError("invalid_jmap_response")
        if any(output.get(key) for key in ("notCreated", "notUpdated", "notDestroyed")):
            raise JmapError("operation_refused")
        return output

    def bootstrap_pending(self):
        try:
            result = self.call("x:Bootstrap/get", {"ids": ["singleton"], "properties": ["id"]}, REGISTRY)
        except JmapError as error:
            if error.code == "method_unavailable":
                return False
            raise
        if "singleton" in (result.get("notFound") or []):
            return False
        entries = result.get("list")
        if entries != [{"id": "singleton"}]:
            raise JmapError("invalid_jmap_response")
        return True

    def temporary_key(self):
        expiry = datetime.now(timezone.utc) + timedelta(minutes=15)
        reply = self.call("x:ApiKey/set", {"create": {"key": {
            "description": "NS8 Inbuxa Admin pairing",
            "expiresAt": expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "permissions": {"@type": "Inherit"},
        }}}, REGISTRY)
        try:
            created = reply["created"]["key"]
            key_id, secret = created["id"], created["secret"]
            if not all(isinstance(value, str) and value for value in (key_id, secret)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise JmapError("invalid_jmap_response") from None
        return key_id, secret

    def register(self, admin_url, replace=False):
        account = self.account()
        reply = self.call("inbuxa:FrontEnds/get", {"accountId": account, "ids": ["singleton"]})
        entries = reply.get("list")
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            raise JmapError("operation_refused")
        managed = entries[0].get("environmentAdminUrl")
        if isinstance(managed, str) and managed:
            if managed.rstrip("/") == admin_url:
                return
            raise ConfigError("admin_url", "managed_admin_url")
        existing = entries[0].get("adminUrl")
        if isinstance(existing, str) and existing.rstrip("/") == admin_url:
            return
        if existing and not replace:
            raise ConfigError("admin_url", "existing_admin_url")
        reply = self.call("inbuxa:FrontEnds/set", {
            "accountId": account, "update": {"singleton": {"adminUrl": admin_url}},
        })
        if not isinstance(reply.get("updated"), dict) or "singleton" not in reply["updated"]:
            raise JmapError("invalid_jmap_response")

    def verify_cors(self, admin_url):
        headers = self.request(SESSION, method="OPTIONS", headers={
            "Origin": admin_url,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        })
        if headers.get("Access-Control-Allow-Origin") != admin_url:
            raise JmapError("cors_not_allowed")
