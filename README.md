# Inbuxa Admin for NethServer 8

This NS8 module installs the [Inbuxa Admin](https://git.coffeylabs.org/inbuxa/inbuxa-admin)
web console for one Inbuxa mail server. The console is a static web app in a
rootless Podman pod; Traefik publishes it, and the browser connects directly to
the configured Inbuxa server. There is no database or persistent container volume.

## Install and configure

Install **Inbuxa Admin** on NS8 3.20.1 or newer. For a development build, use
`add-module <module-image-url> 1` on the NS8 leader.

1. In Settings, enter the console hostname, set up HTTPS, and choose a discovered
   Inbuxa server or enter its public JMAP origin, such as `https://mail.example.org`.
   The origin must be reachable from the node and from browsers that use the
   console. Do not include `/jmap`, a query, or credentials in the URL.
2. Save. For an already registered console, select **Use a console registered on
   the server** and click **Pair server** to verify browser access.
3. To register a console on a configured external server, create an administrator
   API key on that server, select API-key pairing, and import the key on the node
   hosting this NS8 module. The example assumes a private file readable by the
   operator and the `inbuxa-admin1` module on the current node:

   ```bash
   runagent -m inbuxa-admin1 inbuxa-admin-credential api_key < /path/to/private-file
   ```

   Then click **Pair server** in Settings. This registers the console URL and
   checks the server's cross-origin response. Replacing an existing different
   console requires explicit confirmation.
4. For a fresh server in bootstrap mode, select bootstrap pairing and use the
   same command with `recovery_admin` in place of `api_key`. The private file
   contains `username:password`. Pairing verifies bootstrap readiness; complete
   first-time setup in Inbuxa Admin's browser wizard so you can see and keep the
   permanent administrator credentials. After the server is configured, pair
   with an API key. Credentials can be cleared with
   `runagent -m inbuxa-admin1 inbuxa-admin-credential api_key --clear`
   (or `recovery_admin --clear`).

Open the console from Settings or Status. Set up LDAP or OpenID Connect in
**Settings > Security > Sign-in** inside Inbuxa Admin. NS8 hosts the console;
NethServer 6 is an interoperability target for the mail deployment, not a host
for this module. NethServer 6's native IMAP/SMTP stack and generic JMAP servers
are not selectable Inbuxa administration targets.

For the 27.1 release candidate, Admin is pinned independently at
`27.1-rc.32`. Standalone is still the default. To serve one public console
from more than one NS8 node, see [external load balancing](docs/integration.md#external-load-balancing).

## Backup, restore and removal

Use NS8 backups to save the module settings and its private pairing credential
files. The Inbuxa server's configuration and mail are backed up on the server
itself. Restore recreates the console route without requesting a new Let's
Encrypt certificate; enable it in Settings when DNS is ready. A clone on a node
where the original still owns the hostname requires a new hostname.

Use Software Center or `remove-module --no-preserve inbuxa-admin1` to remove
the module. The server-side registration is left in place; remove it or revoke
the imported key on the server when it is no longer needed.

See [the NS8 integration notes](docs/integration.md) for the service record,
pairing modes, and troubleshooting.
