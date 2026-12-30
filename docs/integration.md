# NS8 integration

The systemd user units use `%E/state`, the same path as the core module agent
(`~/.config/state`).

- Providers advertise `module/<id>/srv/http/jmap` with a browser-facing `url`.
  The picker identifies providers by the core `module_uuid` and uses
  `get-configuration` and `list-domains` for optional labels and domain hints.
  The Inbuxa Server module grants access through its standard `reader` role.
  Other providers can be listed from service records even if enrichment is
  unavailable. Partial records without a public origin are not selectable.
- `get-defaults` reads current records. `jmap-changed` and
  `mail-settings-changed` invalidate pairing status if the selected provider
  changes its advertised origin. The console stays on the saved origin until
  the operator reviews and saves the new endpoint. A credential is only used
  with the specific HTTPS origin for which it was imported. Re-enter credentials
  after changing servers.
- `configure-module` accepts `host`, `http2https`, `lets_encrypt`,
  `server_mode`, `mail_server`, `server_url` (alias: `api_base_url`),
  `admin_url`, and `pairing_mode`. `pair-server` accepts only `replace` (boolean).
  Neither task accepts a credential. Import runs locally as the module agent,
  consumes standard input, and stores the value in a mode-0600 file in `state/`.
  `get-configuration` exposes only credential-presence flags.
- Saving checks JMAP reachability. Inbuxa advertises `urn:inbuxa:jmap` only
  in authenticated sessions, and some deployments require authentication to
  access `/jmap/session` at all. Saving an endpoint can succeed before
  authenticated Inbuxa verification. API-key
  pairing checks the authenticated session and uses `inbuxa:FrontEnds/get` and
  `/set`, then checks CORS without authorization. Pre-registered mode only
  verifies browser access; it cannot confirm Inbuxa identity or sign-in.
- Bootstrap mode checks `x:Bootstrap/get`. First-time initialization and
  display of the permanent admin credentials belong to the upstream wizard.
  If a configured server accepts the recovery credential and permits API-key
  creation, `x:ApiKey/set` creates a short-lived registration key that this
  module tries to revoke immediately. The normal configured Inbuxa endpoint
  requires an existing administrator API key.

For troubleshooting, use `api-cli run module/inbuxa-admin1/get-configuration`
to view the saved endpoint, credential flags, pairing result, and HTTP health.
Inspect `runagent -m inbuxa-admin1 systemctl --user status inbuxa-admin.service inbuxa-admin-app.service`
or `runagent -m inbuxa-admin1 podman healthcheck run inbuxa-admin-app` on the
instance's node. A healthy console can still fail sign-in if the remote server
doesn't recognize its origin or the browser cannot reach that server.
