---
name: hyperboiled-inventory
description: Use when someone asks to list or find Hyperboiled servers or projects, check monitoring or SSH key Discovery observations, request fresh single or bulk Discovery, or diagnose an empty inventory, authorization error, or unexpected Hyperboiled MCP connection.
---

# Hyperboiled inventory

Use the configured Hyperboiled MCP connection for read-only inventory. A result describes what the current account can see in its approved boundary at the time of the read.

## Establish the boundary

1. Inspect the selected server's live MCP tool catalog through the client’s `tools/list` or tool picker. Use only advertised tools and input schemas. If the connection is missing or sign-in is needed, use the assistant's native OAuth flow and the [Hyperboiled setup guide](https://hyperboiled.com/get-started.md). The account holder completes sign-in and consent. Keep tokens and sign-in or callback URLs out of the chat, files, and reports.
2. Call `whoami({})` to check the account, organization, bound project when present, and granted scopes. Inventory requires `inventory.read`. `offline_access` enables refresh and confers no inventory or write rights. For a project connection, confirm with `get_project({})`. For an organization connection, use `list_projects` or `resolve_project` when advertised and `get_project({"project_id":"…"})` for an exact visible UUID.
3. If the requested organization or immutable project binding differs, report the mismatch. Use a different connection only when it has been authorized for the intended boundary and the user selected it for this task. Repeat the checks on that connection. A requested scope or browser login is not proof of granted scope or current native access.

## Read and report

| Need | MCP tool and inputs |
| --- | --- |
| List readable servers | `list_servers` takes optional `limit` (1–100, default 25) and `after`. Follow `next_cursor` until null using the same connection and query. This tool has no project or name filter. |
| Find an exact server | Use `resolve_servers` when advertised, with `scope: "inventory.read"` and the supported `ids`, `q`, or `endpoint` arguments. Treat name matches as candidates. For a requested project on an organization connection, match a returned parent group UUID to the exact parent's groups using advertised `list_project_groups` with `kind: "server-group"`, `scope: "inventory.read"`, and `parent: {"project_id":"…"}`. Follow group pages with `after` from `next_cursor` until the group is matched or the cursor is null. If the live reads cannot establish that relationship, report it as unresolved. |
| Check monitoring | Call `get_server_status({"id":"…"})` for the exact readable UUID. Report the returned status and last accepted heartbeat, if present. A heartbeat is an observation, and a missing heartbeat supplies no proof of reachability or host existence. |

If the current tool list lacks a necessary read, use a supported narrower read or report the gap. A 401 calls for checking authentication on the intended connection. If consent just completed, reconnect or reload that MCP server and check `whoami` before starting another login; see [connection recovery](https://hyperboiled.com/get-started.md). A 403 calls for checking the granted scope and current native access. Missing, hidden, ambiguous, partial, and failed results have different meanings. Avoid inferring absence outside the current readable boundary or using SSH, browser sessions, tokens, or direct API calls to bypass visibility.

Return only the fields needed to answer the request. For an audit, include the matched boundary, exact lookup criteria, native status or visible match, observation time, and whether all pages were read. For example, say “No readable match in Project Alpha after all pages were checked” only after confirming that exact project and completing the read. Keep raw tool dumps, unrelated hosts and opaque values out of the report.

## SSH key Discovery

When advertised, `read_ssh_discovery({"server_id":"…"})` reads existing signed observations with `inventory.read` and current View. It does not launch a scan. Keep the returned `job.job_id` as `job_id` on subsequent pages, pass `offset` from `next_offset`, and continue until it is absent. Report the original observation time, Agent, coverage, gaps and stale status. Partial, stale or unknown coverage cannot establish that a key is absent. Discovery describes authorized-key placements, not a negotiated SSH key exchange or a successful login.

For an explicitly requested fresh scan:

1. Resolve each intended server with `get_operation_target` using `kind: "ssh.discovery"`. This needs current View + Discover and `ssh.discover`; when the live tool requests missing scope, use the existing connection's native consent flow in the same boundary, then repeat `whoami` and resolution. A role denial is separate from missing OAuth scope. Keep every requested target in the report, including inactive cards, missing/unsupported Agent and busy targets. Never install Agent or change access to make a scan eligible without authorization.
2. Prepare only targets whose current `blockers` is empty and which include an Agent ID and revision. Keep blocked, inactive and no-Agent targets in the report, outside the batch. Prepare `operation: "ssh.discovery"` with at most 20 items. Each item has a stable UUID `item_id` and `discovery: {server_id, agent_id, expected_revision}` copied from that target. Split larger inventories into batches while retaining all per-host outcomes. Review the exact targets and server-issued digest before submitting the original request once. Honor native capacity and retry instructions. If a target becomes busy or stale and blocks atomic preparation, establish that the original request was never admitted, retain its reason, then re-resolve the remaining targets before a new preparation. Recover an unknown submission through its original request instead.
3. Poll `get_batch_status` for that same `request_id`; recover a lost submit response through the original receipt rather than preparing duplicate work. Accepted/queued/running/processing is not a completed observation. Offline Agents can wait within the native task lifetime. Report complete, partial, failed or expired results per host and read the exact resulting observation with `read_ssh_discovery`, using the item's `discovery.job_id` as `job_id` and its server UUID as `server_id`. Resolve stale or changed bindings again before a new preparation; do not broaden the selection.

A matching member key alone creates neither a managed grant nor panel visibility. SSH config eligibility uses that member's current View and active selected keys in active managed grants. Read your own matches by default; another exact `member_id` requires `ssh.grant` and native Grant authority. Claiming a key, editing a grant and giving resource View are separate authorized actions. A downloaded SSH config is a static file until its owner refreshes it.
