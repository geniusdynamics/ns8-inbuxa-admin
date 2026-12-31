"""Public settings and instance-local credentials for Inbuxa Admin."""

import fcntl
import ipaddress
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

FIELDS = {
    "host": ("TRAEFIK_HOST", ""),
    "http2https": ("TRAEFIK_HTTP2HTTPS", True),
    "lets_encrypt": ("TRAEFIK_LETS_ENCRYPT", False),
    "server_mode": ("SERVER_MODE", "discovered"),
    "mail_server": ("MAIL_SERVER", ""),
    "server_url": ("API_BASE_URL", ""),
    "admin_url": ("ADMIN_URL", ""),
    "pairing_mode": ("PAIRING_MODE", "frontends_only"),
    "replica": ("EXTERNAL_LB_REPLICA", False),
}
MODES = ("bootstrap", "api_key", "frontends_only")
SECRETS = ("api_key", "recovery_admin")
HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


class ConfigError(ValueError):
    def __init__(self, field, code):
        self.field = field
        self.code = code
        super().__init__(code)


def state():
    return Path(os.environ["AGENT_STATE_DIR"])


@contextmanager
def settings_lock():
    with (state() / ".inbuxa-admin.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_private(name, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=state(),
                                     prefix="." + name + ".", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(state() / name)
        finally:
            temporary.unlink(missing_ok=True)


def read_private(name):
    try:
        return (state() / name).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def hostname(value, field="host"):
    name = value.lower().rstrip(".")
    if len(name) > 253 or not re.fullmatch(rf"{HOST_LABEL}(?:\.{HOST_LABEL})+", name):
        raise ConfigError(field, "invalid_host")
    return name


def origin(value, field="server_url"):
    # This value is also interpolated into upstream HTML and nginx CSP.
    if not re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]{1,5})?/?", value):
        raise ConfigError(field, "invalid_origin")
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
        if port == 0:
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            host = hostname(host, field)
        else:
            host = f"[{address}]" if address.version == 6 else str(address)
    except ValueError:
        raise ConfigError(field, "invalid_origin") from None
    default_port = 443 if parts.scheme == "https" else 80
    suffix = f":{port}" if port and port != default_port else ""
    return f"{parts.scheme}://{host}{suffix}"


def settings(env):
    return {
        field: env.get(key, str(default)).lower() == "true"
        if isinstance(default, bool) else env.get(key, default)
        for field, (key, default) in FIELDS.items()
    }


def environment(config):
    return {key: str(config[field]) for field, (key, _) in FIELDS.items()}


def validate(request, current, providers):
    config = {**current, **request}
    config["host"] = hostname(config["host"])
    mode = config["server_mode"]
    if mode not in ("discovered", "manual"):
        raise ConfigError("server_mode", "invalid_server_mode")
    if config["pairing_mode"] not in MODES:
        raise ConfigError("pairing_mode", "invalid_pairing_mode")
    if mode == "discovered":
        try:
            config["mail_server"] = str(UUID(config["mail_server"]))
        except ValueError:
            raise ConfigError("mail_server", "select_server") from None
        provider = providers.get(config["mail_server"])
        if not provider:
            raise ConfigError("mail_server", "server_not_found")
        config["server_url"] = provider["url"]
    else:
        config["mail_server"] = ""
        if "server_url" in request and "api_base_url" in request:
            if origin(request["server_url"]) != origin(request["api_base_url"]):
                raise ConfigError("server_url", "conflicting_server_urls")
        config["server_url"] = request.get("api_base_url", config["server_url"])
    config["server_url"] = origin(config["server_url"])
    scheme = "https" if config["http2https"] or config["lets_encrypt"] else "http"
    admin_url = request.get("admin_url", "")
    if not any(config[key] != current[key] for key in ("host", "http2https", "lets_encrypt")):
        admin_url = request.get("admin_url", current["admin_url"])
    if config["replica"]:
        config["admin_url"] = origin(admin_url, "admin_url")
        if urlsplit(config["admin_url"]).hostname == config["host"]:
            raise ConfigError("admin_url", "replica_needs_distinct_host")
        if config["pairing_mode"] != "frontends_only":
            raise ConfigError("pairing_mode", "replica_read_only")
    else:
        config["admin_url"] = origin(admin_url or f"{scheme}://{config['host']}", "admin_url")
    if not config["replica"] and urlsplit(config["admin_url"]).hostname != config["host"]:
        raise ConfigError("admin_url", "admin_host_mismatch")
    if (config["replica"] or scheme == "https") and not config["admin_url"].startswith("https://"):
        raise ConfigError("admin_url", "admin_requires_https")
    if config["admin_url"].startswith("https://") and not config["server_url"].startswith("https://"):
        raise ConfigError("server_url", "mixed_content")
    return config


def credential(name, server_url):
    bound_url, _, value = read_private(name).partition("\n")
    return value if bound_url == server_url else ""


def validate_credential(name, value):
    if not value or len(value) > 4096 or not value.isascii() or not value.isprintable():
        raise ConfigError(name, "invalid_credential")
    if name == "api_key" and any(char.isspace() for char in value):
        raise ConfigError(name, "invalid_credential")
    if name == "recovery_admin":
        username, _, password = value.partition(":")
        if not username or not password or any(char.isspace() for char in username):
            raise ConfigError(name, "invalid_credential")
    return value
