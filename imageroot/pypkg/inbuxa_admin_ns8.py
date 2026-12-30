"""NS8 integration for the console and its selected mail server."""

import json
import os
import subprocess
import sys
from uuid import UUID

import agent

import inbuxa_admin_conf as conf
from inbuxa_admin_jmap import Client, JmapError, HTTP, REGISTRY

POD = "inbuxa-admin.service"
APP = "inbuxa-admin-app.service"


def current():
    return conf.settings(agent.read_envfile(str(conf.state() / "environment")))


def providers(details=False):
    found = {}
    with agent.redis_connect(use_replica=True) as redis:
        records = agent.list_service_providers(redis, "jmap", "http", sortby="module_seq_desc")
    for record in records:
        module = record.get("module_id")
        try:
            uuid = str(UUID(record.get("module_uuid") or ""))
            url = conf.origin(record.get("url") or "")
        except ValueError:
            continue
        if not module or uuid in found:
            continue
        found[uuid] = {
            "module_id": module, "module_uuid": uuid, "url": url,
            "label": record.get("ui_name") or module,
            "domains": [],
        }
    if details and found:
        ordered = list(found.values())
        results = agent.tasks.runp([
            {"agent_id": "module/" + item["module_id"], "action": action, "data": {}}
            for item in ordered for action in ("get-configuration", "list-domains")
        ], extra={"isNotificationHidden": True})
        for index, item in enumerate(ordered):
            config, domains = [task_output(result) for result in results[index * 2:index * 2 + 2]]
            listed = domains if isinstance(domains, list) else []
            names = {domain["domain"] for domain in listed if isinstance(domain, dict)
                     and isinstance(domain.get("domain"), str) and domain["domain"]}
            if isinstance(config, dict) and isinstance(config.get("mail_domain"), str) and config["mail_domain"]:
                names.add(config["mail_domain"])
            item["domains"] = sorted(names)
    return found


def task_output(result):
    if isinstance(result, dict) and result.get("exit_code") == 0:
        return result.get("output")
    return None


def validation_failure(error):
    agent.set_status("validation-failed")
    json.dump([{"field": error.field, "parameter": error.field, "error": error.code, "value": ""}], sys.stdout)
    raise SystemExit(2)


def render(config):
    url = conf.origin(config["server_url"]) if config["server_url"] else ""
    conf.write_private("admin.env", f"API_BASE_URL={url}\n")


def systemctl(*args):
    subprocess.run(["systemctl", "--user", *args], stdout=sys.stderr, check=True)


def activate(config):
    agent.set_route({
        "instance": os.environ["MODULE_ID"],
        "url": "http://127.0.0.1:" + os.environ["TCP_PORT"],
        **{field: config[field] for field in ("host", "http2https", "lets_encrypt")},
    })
    agent.mset_env(conf.environment(config))
    render(config)
    systemctl("daemon-reload")
    systemctl("enable", POD)
    systemctl("restart", POD, APP)


def probe(config):
    url = config["server_url"]
    key = conf.credential("api_key", url) if config["pairing_mode"] == "api_key" else ""
    recovery = conf.credential("recovery_admin", url) if config["pairing_mode"] == "bootstrap" else ""
    try:
        # Upstream adds its Inbuxa capability only to the authenticated
        # session. Before import, validate the anonymous JMAP endpoint.
        Client(url, api_key=key, recovery_admin=recovery).session(require_inbuxa=bool(key or recovery))
    except JmapError as error:
        # A proxy can also require authentication for the public session.
        # Allow settings to be saved before the protected credential import.
        if error.code not in ("server_auth_required", "credential_refused"):
            raise


def configure(request):
    with conf.settings_lock():
        saved = current()
        mode = request.get("server_mode", saved["server_mode"])
        config = conf.validate(request, saved, providers() if mode == "discovered" else {})
        if config["host"] != saved["host"] and agent.http_route_in_use(domain=config["host"]):
            raise conf.ConfigError("host", "domain_already_used_in_traefik")
        probe(config)
        activate(config)
        if pairing_target(saved) != pairing_target(config):
            conf.write_private("pairing.json", "")
        if saved["server_url"] != config["server_url"]:
            for name in conf.SECRETS:
                conf.write_private(name, "")


def pairing_target(config):
    return [config[key] for key in ("server_url", "admin_url", "mail_server", "pairing_mode")]


def set_pairing_state(config, status):
    conf.write_private("pairing.json", json.dumps({"target": pairing_target(config), "status": status}))


def provider_changed(config):
    if config["server_mode"] != "discovered" or not config["server_url"]:
        return False
    provider = providers().get(config["mail_server"], {})
    return provider.get("url") != config["server_url"]


def pair(request):
    with conf.settings_lock():
        config = current()
        if not config["server_url"] or not config["admin_url"]:
            raise conf.ConfigError("server_url", "configure_first")
        if provider_changed(config):
            raise conf.ConfigError("mail_server", "provider_changed")
        url = config["server_url"]
        admin_url = config["admin_url"]
        mode = config["pairing_mode"]
        set_pairing_state(config, "unpaired")
        if mode == "frontends_only":
            probe(config)
            Client(url).verify_cors(admin_url)
            status = "cors_verified"
        elif mode == "api_key":
            key = conf.credential("api_key", url)
            if not key:
                raise conf.ConfigError("api_key", "credential_missing")
            Client(url, api_key=key).register(admin_url, request.get("replace", False))
            Client(url).verify_cors(admin_url)
            status = "paired"
        else:
            status = pair_bootstrap(config, request.get("replace", False))
        set_pairing_state(config, status)
        return {"pairing_state": status}


def pair_bootstrap(config, replace):
    url = config["server_url"]
    credential = conf.credential("recovery_admin", url)
    if not credential:
        raise conf.ConfigError("recovery_admin", "credential_missing")
    bootstrap = Client(url, recovery_admin=credential)
    bootstrap.session()
    if bootstrap.bootstrap_pending():
        # The browser wizard displays the new permanent admin password once.
        # Completing x:Bootstrap/set here would strand that password on this
        # agent and cannot restart an independently managed server.
        return "bootstrap_ready"
    key_id, secret = bootstrap.temporary_key()
    authorized = Client(url, api_key=secret)
    try:
        authorized.register(config["admin_url"], replace)
        Client(url).verify_cors(config["admin_url"])
    finally:
        try:
            authorized.call("x:ApiKey/set", {"destroy": [key_id]}, REGISTRY)
        except JmapError:
            print(agent.SD_WARNING + "Temporary pairing key could not be deleted; it expires automatically.", file=sys.stderr)
    return "paired"


def configuration():
    with conf.settings_lock():
        config = current()
        config["api_base_url"] = config["server_url"]
        config["configured"] = bool(config["host"] and config["server_url"])
        for name in conf.SECRETS:
            config["has_" + name] = bool(conf.credential(name, config["server_url"]))
        config["pairing_state"] = "unpaired"
        record = json.loads(conf.read_private("pairing.json") or "{}")
        if record.get("target") == pairing_target(config):
            config["pairing_state"] = record["status"]
        if provider_changed(config):
            config["pairing_state"] = "provider_changed"
    config["healthy"] = False
    if config["configured"]:
        try:
            with HTTP.open(f"http://127.0.0.1:{int(os.environ['TCP_PORT'])}/", timeout=3) as response:
                config["healthy"] = response.status == 200
        except (OSError, ValueError):
            pass
    return config


def recover(clone=False):
    with conf.settings_lock():
        config = current()
        if not config["host"] or not config["server_url"]:
            return
        # If the source still owns the hostname on this node, the clone
        # must choose its own hostname before the console comes online.
        if clone and agent.http_route_in_use(domain=config["host"]):
            agent.mset_env({"TRAEFIK_HOST": "", "ADMIN_URL": "", "TRAEFIK_LETS_ENCRYPT": "False"})
            return
        config["lets_encrypt"] = False
        activate(config)
