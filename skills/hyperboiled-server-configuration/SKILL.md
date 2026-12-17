---
name: hyperboiled-server-configuration
description: Use when someone asks to set, change or reset a server's shared SSH alias, rename its inventory card, correct its recorded SSH port, change its environment, toggle its Web Terminal setting or mark its inventory card Inactive through Hyperboiled.
---

# Hyperboiled server configuration

Use the selected Hyperboiled MCP connection to change only the requested server settings or mark the requested inventory cards Inactive. Inactive is an inventory status; it does not stop or delete the host. A preview ends with the observed values and proposed patch. An explicit request with exact choices authorizes that patch; ask about unresolved targets or values that would change the action. For a normal new-server import, the import skill includes choosing and applying a readable alias unless the user provided one or requested the technical default. A request to fill missing aliases on an existing inventory likewise authorizes choosing readable names for those default-alias records. Shared SSH aliases belong to server inventory. They do not select a Linux username or change SSH grants.

## Resolve the exact server and current permission

1. Inspect the live tool catalog and call `whoami` to check the account, organization, bound project and granted scopes. Confirm `get_project({})` for a project connection. Resolve the intended UUID with `resolve_servers` using `scope: "inventory.read"`; verify the name, endpoint and intended placement. Follow pages and resolve ambiguous names before preparing a write.
2. For a configuration patch, use the following resolver. An Inactive-only request skips it and uses the Mark a server card Inactive section below. Configuration requires `servers.configure` and current Configure authority on the exact server. Call `get_catalog_target` with `operation: "servers.configure"` and the resolved UUID as `target_id`. It returns `target.id` and the current opaque `revision`; an active server also includes `ssh_alias: {alias, is_default}` when supported by the deployed catalog. Aliases can be changed only on active cards. Other settings have their own native eligibility checks. Use the actual advertised schema. An installed Agent or an SSH grant is not required just to edit inventory settings.
3. Before the first write, check the scopes and native eligibility for every action in the requested task. For configuration plus Inactive, check both `servers.configure` and `servers.inactive`. Preserve the full scope list from the challenges, including `offline_access` for an existing stay-connected grant; `whoami` may list only action scopes. Request only missing permissions together through the existing connection, following [Add permissions to an existing connection](https://hyperboiled.com/get-started.md). Verify `whoami` in the actual client after consent and continue the unfinished actions. A native role denial or unavailable operation is separate. Keep credentials and consent/callback URLs private.

## Prepare the requested patch

Each `prepare_batch` item has **two fields**: a fresh UUID `item_id` and the `server_configure` payload. Put `server_id`, `expected_revision` and the requested settings **inside** that payload. `target_id` is the resolver input; it is not the write field. Do not put an ID or revision beside `server_configure`.

For example, set the shared SSH alias with the following shape. Replace both illustrative UUIDs with a fresh item UUID and the resolved server UUID, and copy the current revision verbatim:

```json
{
  "operation": "servers.configure",
  "items": [
    {
      "item_id": "7924fe80-2240-4d30-9d79-a7f234fc7fc6",
      "server_configure": {
        "server_id": "83def4c9-dc31-43c3-8cee-c7176101935c",
        "expected_revision": "<get_catalog_target.revision>",
        "ssh_alias": "stage-api"
      }
    }
  ]
}
```

To **restore the standard alias**, resolve a fresh revision and use the same structure with `"ssh_alias": null`. Omitting `ssh_alias` preserves the current alias. Do not submit the displayed `hb-<UUID without hyphens>` standard alias as a custom string: it is 35 characters, while custom aliases are limited to 32.

Custom aliases start with a lowercase ASCII letter and contain only lowercase letters, digits, hyphens or underscores. They are unique across the organization, including names held by inactive servers. On `alias_unavailable`, keep the requested target. For an explicit user-provided name, report the conflict or ask for another name; do not silently substitute one. When the task delegates naming to the agent, select a readable purpose, project or numeric suffix and resolve again, at most three candidates per server. Never take another server’s alias. For a request to fill missing aliases, page the readable inventory, skip inactive servers, configure only records confirmed as `is_default: true`, and preserve existing custom names. Do not present an inventory read as proof that an alias is globally available.

The other supported patch fields are `name`, `environment` and `web_terminal_enabled`. Include only the settings requested and supported by the live schema. Keep unspecified fields absent; do not copy old values or infer defaults. When the live schema advertises `port`, a verified endpoint correction uses `server_configure.port` as an integer from 1 to 65535 with the fresh target revision. This updates the card and future SSH config exports, not the host's sshd configuration. It preserves host-key pinning, Agent identity and existing grants; an installed Agent is not required for this inventory edit. Pending SSH checks and application Terminal tickets for the old endpoint are retired. Active bootstrap/recovery or attached host operations can block the change. Report the conflict and resolve again after it ends. Verify the resulting endpoint with `resolve_servers`; do not test another host or weaken host-key verification. Host addresses, Linux users, keys and grants are outside this patch.

## Mark a server card Inactive

This separate operation needs `servers.inactive` and the user's current native authority. Resolve the exact cards with `resolve_servers({"scope":"servers.inactive","ids":["<server UUID>"],"limit":100})`. Copy each returned `revision` and current `inactive` boolean. If configuration changed the card first, resolve it again before preparing Inactive.

Use `prepare_batch` with this shape, substituting a fresh item UUID, the exact server UUID and freshly observed revision/state:

```json
{
  "operation": "servers.inactive",
  "items": [{
    "item_id": "7924fe80-2240-4d30-9d79-a7f234fc7fc6",
    "inactive": {
      "server_id": "83def4c9-dc31-43c3-8cee-c7176101935c",
      "expected_revision": "<resolve_servers.items[].revision>",
      "expected_inactive": false
    }
  }]
}
```

`expected_inactive` is the current observed value, not the desired state. The operation marks the card Inactive; there is no `inactive: true` field inside the payload and no `server_inactive` payload. Reactivation is not supported by this operation. Inspect, submit and verify its receipt as below, then reread the exact IDs with `resolve_servers` under `inventory.read` to check `inactive: true`. Do not replace an unavailable inventory action with SSH shutdown or cloud deletion.

## Submit and verify

- Prepare at most 20 exact items/targets within the advertised limit. Keep each `item_id` stable within that preparation. Inspect the prepared operation, items and target IDs, then submit only its server-issued `request_id` and `digest` before expiry. Preparation alone does not change settings.
- If a submit response is lost, read `get_batch_status` for the original request on the same connection. Resolve that outcome before considering another preparation; do not create a new batch to resolve an unknown write. Honor native retry/busy instructions. A stale revision requires rereading the exact target and retaining the user's requested choices.
- Check the native receipt for each item. For configuration, reread `get_catalog_target` for the effective alias and target name; use `resolve_servers` to verify an environment change. These reads do not expose the Web Terminal setting: when a requested setting has no advertised readback, report its native applied receipt without claiming an independently verified value. Alias-only configuration is applied in the application and does not wait for Agent reconciliation. Report a blocked, failed or unknown result accurately rather than declaring success from preparation.
- Shared alias changes appear in the app and new SSH config downloads. An already installed local SSH config refreshes when its owner runs the installer again; changing an alias does not itself edit that local file.
