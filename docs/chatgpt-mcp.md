# Read-only ChatGPT access for PlantCare

The optional MCP resource server is disabled by default. Enabling the add-on option alone grants nobody access. No public listener, account or tunnel is created.

## Access boundary

An operator verifies the end user at the OAuth issuer and grants a list of plant aliases for that subject. The grant is independent of Home Assistant and LAN authentication. Removing a Home Assistant account does not remove an OAuth grant. Revoke both when access changes.

- `plantcare_status` shows only active authorized aliases, current state, last reading time and measurements.
- `plantcare_readings` returns up to 30 recent readings for one granted alias and one metric. Supported metrics are moisture, temperature, battery and illuminance.
- Choose neutral aliases. Names, rooms, internal IDs, Home Assistant entities, photos, notes and care actions are excluded. No write tools exist.

A query reads the existing plant database. This feature does not encrypt the existing database or backups. Use encrypted host storage and protect the policy file and backups. Successful tools record a pseudonymous subject hash, action and time in the local audit log. ChatGPT receives authorized results and retains them according to its own settings. Revoking access does not recall prior responses.

## Configuration after approval

1. Register a dedicated ChatGPT OAuth client with an authorization server providing discovery, resource indicators, authorization code with S256 PKCE, MFA and explicit consent. Register only the exact [ChatGPT callback](https://developers.openai.com/plugins/build/auth). Use revocable rotating refresh tokens if refresh is needed. The audience and client must be separate from Budgit.
2. Require RS256 access tokens with type `at+jwt`, the exact HTTPS issuer, a single audience matching the public HTTPS /mcp resource, client_id, sub, scope `plantcare:read`, iat and exp. Maximum token lifetime is 600 seconds. The issuer URL must be canonical, including a trailing slash for a bare host. Pin its verified RSA public key of at least 2048 bits.
3. Provision a private JSON policy outside the repository and web root. The following is a template with intentionally expired Unix timestamps. Set issued_after to the start of the grant. Existing policies remain limited to 30 days. For an explicitly approved longer term, add `"annual": true` inside that grant and set expires no later than the UTC anniversary (February 28 for leap-day starts). The Budgit issuer requires a new connection after 90 days without successful token renewal or one year from consent, whichever comes first. App access requires both a valid connection and an unexpired plant grant. Token renewal never changes the plants or extends their grant. Link each alias to an existing plant ID. Never give a user another household's mapping.

```json
{
  "issuer": "https://identity.example/",
  "resource": "https://plants.example/mcp",
  "client_id": "registered-client-id",
  "public_key": "-----BEGIN PUBLIC KEY-----\nREPLACE_WITH_VERIFIED_PUBLIC_KEY\n-----END PUBLIC KEY-----",
  "grants": {
    "verified-issuer-subject": {
      "issued_after": 1700000000,
      "expires": 1700086400,
      "dashboard": {
        "ha_user_id": "0123456789abcdef0123456789abcdef",
        "google_account": "garden@example.org"
      },
      "plants": { "fern": "local-plant-id" }
    }
  }
}
```

4. For the Home Assistant add-on use /data/secrets/chatgpt-policy.json and turn on **Read-only ChatGPT access** in add-on configuration, then restart. For a standalone process set `PLANTCARE_MCP_POLICY_FILE` to the file path. Missing or malformed policy at startup keeps MCP disabled. Check the local log for `chatgpt_disabled_invalid_policy`. Never put tokens, private keys or passwords in this file.
5. At an approved HTTPS gateway, allow only POST /mcp and GET /.well-known/oauth-protected-resource/mcp. Require the exact host and forward it unchanged over a protected tunnel or local connection. Reject query strings, cookies, forwarded identity headers and all other paths. Disable caching and sensitive logging. Limit bodies to 16 KiB and apply edge rate limits. The app limits verified subjects to 60 requests per minute. **Never forward LAN port 8098, Supervisor ingress 8099 or the Home Assistant UI to the public internet.**

## Personal controls in PlantCare

Before installing a generated policy, add the `dashboard` block above to each
participating subject. Match the issuer's verified Google subject to the correct
Home Assistant user ID (32 lowercase hex characters). Verify the account label
independently. It is for display only and is never accepted as a credential.
A masked label such as `g***@example.org` is supported. Use exactly one grant
per Home Assistant user. Duplicate bindings disable the policy.

Open **PlantCare → Settings → ChatGPT** through Home Assistant. The Supervisor
provides [the authenticated user ID](https://github.com/home-assistant/supervisor/blob/main/supervisor/api/ingress.py).
A shared LAN session cannot manage these permissions. Only active plants on
the administrator's list are offered. Each linked user starts with no plants
shared. Choose plants, save, then connect from ChatGPT and approve Google sign-in.
The expiry shown is for the local plant permission. Last request comes from
the local tool audit log and does not establish whether the OAuth session is
still valid.

Existing grants without a dashboard binding remain operator-managed. Once
a selection is saved, removing the binding or changing the grant won't expand
that selection. Changed grants need a new selection. **Revoke access** clears
the selection, blocking requests even with existing tokens. This does not
disconnect the Google account or delete previous responses. To end the OAuth
connection as well, disconnect the app in ChatGPT and revoke it at the issuer.
Selections and revocations are stored locally in the existing settings table.
Review permissions after restoring any backup.

## Verification and revocation

Run the backend and frontend checks in AGENTS.md, check the startup script with `sh -n plant-care/rootfs/run-plantcare.sh` and build both image architectures. Test with synthetic plants through the actual gateway. Confirm discovery, 401 without a bearer token, login, separate accounts, wrong-audience rejection, grant expiry, token refresh, alias removal, logging and denial of dashboard routes. Test Home Assistant ingress and LAN access independently.

Atomically replace the policy to narrow or remove a grant. The server rechecks it on every tool call and before returning data. Reset issued_after when adding access, then obtain a fresh token. Restart for issuer, resource, key or client changes. An issuer-only token revocation may take up to 10 minutes to take effect. For immediate shutdown block the gateway, clear grants, turn off the add-on option or unset the standalone variable and restart. After restoring a backup, verify that no stale grants have been reactivated before permitting gateway traffic.
