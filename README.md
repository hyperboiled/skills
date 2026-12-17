# Hyperboiled Agent Skills

Find and import servers, configure shared SSH aliases, install Agent, troubleshoot SSH, and manage project access. The plugin bundles [Agent Skills](https://agentskills.io/specification) and a Hyperboiled MCP connection.

[See a two-server example](https://hyperboiled.com/mcp). Follow a teammate’s SSH access request from project selection to a separate result for each host. You can view the example without signing in.

## Try a local report before you install

Did Ansible reach every host when a contractor left? Open a report with one host missing from the run, one unreachable, and a rotation marked closed even though the old fingerprint came back.

From the repository root with Python 3.10+, run either demo and open its HTML file. Both use fictional data. No account, SSH connection, packages or API calls are needed.

```sh
python3 -B skills/hyperboiled-ssh-access-review/scripts/review.py --demo --html access.html
python3 -B skills/hyperboiled-ssh-pq-audit/scripts/report.py --demo --html warning.html
```

| What you want to know | Start here | Bring your own data |
| --- | --- | --- |
| Which servers did the offboarding run miss? | [SSH access review](skills/hyperboiled-ssh-access-review/SKILL.md) | Saved Ansible inventory JSON or host list, plus the play recap or Runner stats event |
| Why does OpenSSH warn on my laptop but not in CI? | [SSH post-quantum audit](skills/hyperboiled-ssh-pq-audit/SKILL.md) | Existing SSH session evidence for each client |
| The new key works. Can we retire the old one? | [SSH key rotation](skills/hyperboiled-ssh-pq-rotation/SKILL.md) | Recorded outcomes for the account after deployment |

For a coverage report, compare your intended inventory with a saved run. No spreadsheet required.

```sh
python3 -B skills/hyperboiled-ssh-access-review/scripts/review.py --inventory inventory.json --recap run.txt --html coverage.html
```

A recap alone cannot establish key removal. If you already have the [offboarding](https://hyperboiled.com/guides/ssh-offboarding-checklist) or [rotation](https://hyperboiled.com/guides/ssh-key-rotation) tracker, add `--records tracker.csv` to check the rows as well. Keep real inputs and HTML on your own machine. A cloud assistant may receive any files or terminal output you share with it.

## Install the plugin

Install for Codex or Claude Code. The plugin includes the production MCP connection. If you already configured that endpoint, [install the skills only](#install-skills-only). [Hyperboiled setup guide](https://hyperboiled.com/get-started.md)

### Codex

```sh
codex plugin marketplace add hyperboiled/skills
codex plugin add hyperboiled@hyperboiled
```

Start a new session in your working project if needed to load the plugin. The MCP server appears as `hyperboiled`; use the actual entry name if it differs.

**Desktop:** choose **Authenticate** for Hyperboiled in the desktop app. After consent, check that Hyperboiled tools are available and run `whoami` in that same Desktop session.

For terminal-only login, or if native sign-in is unavailable, use [Codex CLI](#codex-cli) in Troubleshooting.

### Claude Code

```sh
claude plugin marketplace add hyperboiled/skills
claude plugin install hyperboiled@hyperboiled
```

Open Claude Code in your working project. Run `/reload-plugins` if the session is already open. In `/mcp`, select the bundled Hyperboiled server and choose **Authenticate**. The bundled server requests inventory access and session renewal. For terminal-only login, use [Claude Code from a terminal](#claude-code-from-a-terminal). [Claude Code marketplace](https://code.claude.com/docs/en/plugins/create-marketplace) · [Claude Code MCP](https://code.claude.com/docs/en/mcp#authenticate-with-remote-mcp-servers)

### GitHub Copilot in VS Code

Add the repository as a marketplace in **Agent Customizations**, then install Hyperboiled. Open the supplied server with **MCP: List Servers** and authenticate. Start with **Read inventory** in Hyperboiled. [VS Code agent plugins](https://code.visualstudio.com/docs/copilot/customization/agent-plugins) · [VS Code MCP](https://code.visualstudio.com/docs/copilot/customization/mcp-servers)

## Install skills only

Run this from your working project. Use your client's name in `--agent`.

```sh
npx -y skills add hyperboiled/skills --agent cursor --skill '*' --yes
```

Start a fresh session and reuse your MCP connection for the intended environment. For a new Cursor connection or another client, follow the setup guide. [Hyperboiled setup guide](https://hyperboiled.com/get-started.md)

## Verify the connection

The account holder completes browser consent on the intended Hyperboiled origin. Select the intended organization or project and start with **Read inventory**. Run `whoami` and check the account, organization, project if selected, and granted scopes before using other tools. Your current Hyperboiled permissions apply on each call.

### Add permissions to an existing connection

1. Before the first change, use `whoami` and the live tool catalog to check permissions for the full requested task. Use advertised read-only eligibility checks when available.
2. On a scope challenge, request only the missing permissions together. Start with the full challenge scope list; preserve existing scopes and `offline_access` for an existing stay-connected connection, which `whoami` may omit from its action scopes. Keep the same account, project or organization, and existing grant.
3. Use the client's native **Reconnect** flow. The account holder completes consent and chooses **Update an existing connection** when offered. For a terminal-only client or an unavailable scoped prompt, follow [Troubleshooting](#troubleshooting).
4. After consent, verify `whoami` in the actual client, reread the exact targets and revisions, and continue unfinished actions. Check original receipts for writes whose outcome is unknown; do not repeat completed changes.

If consent is declined, keep the current grant and report the unfinished action. If the operation is unavailable in this client, offer its Hyperboiled app action.

A native role denial requires an authorized resource manager. Treat a missing scope, an unavailable operation and a client session that has not refreshed as separate failures. Use [Troubleshooting](#troubleshooting) for client-session recovery or unsupported consent flows.

## Troubleshooting

Use the section for your client when native sign-in or scoped reconnection is unavailable, or when tools still require authentication after consent.

### Codex CLI

**Using CLI from Desktop:** confirm Desktop's credential storage before starting login. Use the matching Codex executable/version, working project, profile, `CODEX_HOME` and MCP entry. On installed macOS Desktop builds that use it, the boolean `secret-auth-storage-enabled: true` in `~/Library/Application Support/Codex/statsig-state.json` confirms Secrets; read only that boolean. Use the effective client configuration for other cases, or Desktop **Authenticate** when the storage cannot be confirmed.

For confirmed Secrets storage:

```sh
codex --enable secret_auth_storage mcp login hyperboiled --scopes inventory.read,offline_access
```

For confirmed Direct storage, replace `--enable secret_auth_storage` with `--disable secret_auth_storage` in that command. These flags apply to that invocation. Keep global storage settings and existing credentials unchanged. After consent, reconnect the MCP server or start a fresh Desktop session if needed, then verify tools and `whoami` in Desktop. A successful shell login alone does not verify Desktop access.

**Standalone CLI:** request inventory and session renewal explicitly:

```sh
codex mcp login hyperboiled --scopes inventory.read,offline_access
```

**For either CLI path:** complete consent in the browser opened by Codex. When the browser runs on the same computer, its loopback redirect returns to the waiting CLI automatically; no callback needs to be copied. If Codex opens the wrong browser profile, open the printed sign-in link in your usual profile. Keep sign-in and callback URLs out of chat and logs. For an existing connection, keep the same account and project or organization, and include all currently granted scopes plus the approved additions in `--scopes`.

**Manual, headless or remote CLI fallback:** add `--no-browser` to the matching command above to open the printed sign-in link yourself. A browser on the same computer can still complete the loopback redirect automatically. If the browser runs on another computer or cannot reach the waiting CLI, paste the full redirected URL from its address bar directly into that CLI, even if the localhost page does not load. Keep the same Desktop credential-storage option when using this fallback. [Codex MCP documentation](https://developers.openai.com/codex/mcp) · [Storage selection in Codex 0.178.0-alpha.5](https://github.com/openai/codex/blob/rust-v0.178.0-alpha.5/codex-rs/core/src/config/auth_keyring.rs#L104)

**Add permissions from CLI:** for a read-only connection used to register servers, the scope example is:

```sh
codex mcp login hyperboiled --scopes inventory.read,offline_access,servers.create
```

Use the actual MCP entry and the full challenge scope list plus the missing permissions for the requested task. For Desktop, apply the matching credential-storage option above. Keep the existing account and boundary, and verify `whoami` in Desktop after consent.

### Claude Code from a terminal

Use this standalone setup for a shell-only session. Start with the login command if the matching standalone entry is already configured.

```sh
claude mcp add-json hyperboiled '{"type":"http","url":"https://app.hyperboiled.com/api/v1/mcp","oauth":{"scopes":"inventory.read offline_access"}}'
claude mcp login hyperboiled --no-browser
```

The user opens the printed sign-in link in their usual browser profile. Continue with [Verify the connection](#verify-the-connection).

The bundled connection uses a fixed read-scope list. For writes, use an editable standalone entry. Keep its verified URL and existing scopes, append the required scopes in `oauth.scopes`, and authenticate it again. If an earlier grant is absent from the picker because the entry has a different OAuth client, ask the account holder to approve a separate connection for the same project or organization.

For a new standalone entry on public Hyperboiled, this example adds server-creation scope. Use the verified endpoint and scope list for your actual task.

```sh
claude mcp add-json hyperboiled-write '{"type":"http","url":"https://app.hyperboiled.com/api/v1/mcp","oauth":{"scopes":"inventory.read offline_access servers.create"}}'
claude mcp login hyperboiled-write --no-browser
```

### Cursor connection settings and CLI

Reuse an existing Hyperboiled connection to `https://app.hyperboiled.com/api/v1/mcp`. If it is missing, add the entry below to `mcpServers` in `.cursor/mcp.json`, or in `~/.cursor/mcp.json` if working outside a project. Keep any other MCP entries.

```json
{
  "mcpServers": {
    "hyperboiled": { "url": "https://app.hyperboiled.com/api/v1/mcp" }
  }
}
```

If authorization is needed, choose **Connect** in Cursor MCP settings. In Cursor Agent CLI, enable the server if needed before signing in. Use the configured name if it differs from `hyperboiled`.

```sh
agent mcp enable hyperboiled
agent mcp login hyperboiled
```

If the skills or MCP tools do not appear after setup, restart Cursor and continue with the inventory check.

For writes, use the existing connection's login or reconnect flow if consent displays the missing permission. If the client supports an explicit scope list, preserve the current grant and add only the required scopes there. If neither is available, offer the corresponding Hyperboiled app action or an explicit-scope client for the same project or organization. Do not treat unavailable consent as a role denial.

### Signed in, but tools still require authentication

If OAuth completed but tools still return **Authentication required**, reconnect or reload that MCP server in the actual client, then recheck `whoami` before starting another consent. A successful shell login alone does not verify Desktop access. If the client cannot refresh its session, report the client-session problem separately from a native role denial. Once the grant is verified, resolve fresh targets and continue the unfinished task using the original receipts for uncertain writes.

## Audit SSH post-quantum readiness

Audit the hosts in your inventory, then use the findings to decide which keys need rotating. The two skills accept a host list, static Ansible inventory, a trusted inventory export or scoped Hyperboiled inventory. You can use them with your own inventory without a Hyperboiled account.

> Audit the hosts in inventory.yml for the ops account. Use our approved access path. Show negotiated key exchange, host authentication, user authentication and the keys in the reviewed files. Keep every missing observation visible and give me an HTML report.

> Use this report to plan key rotation across the affected hosts and accounts. Start with a staging host, verify the new login, then guide me through the remaining hosts in batches. After Ansible runs, show where the new key works, where the old key is gone, and which hosts are still pending.

A green result applies to the recorded checks, endpoints and time. Hyperboiled inventory or a list of supported algorithms alone cannot verify a handshake. If only the key exchange needs upgrading, the existing login key can stay in place. Hybrid user-key installation through Hyperboiled depends on the deployed key validator. [OpenSSH release notes](https://www.openbsd.org/openssh/releasenotes.html)

This report came from a disposable OpenSSH 10.6p2 session using a pre-pinned host key and a separate user key. Its only authorized keys file was checked separately.

![Four SSH checks passed on one lab host and account](assets/ssh-pq-report.png)

## Skills

| Skill | Example request |
| --- | --- |
| [Inventory](skills/hyperboiled-inventory/SKILL.md) | “Show the servers in Project Alpha and tell me when Agent last checked in on staging.” |
| [Server import](skills/hyperboiled-server-import/SKILL.md) | “Preview the hosts in this Ansible inventory for Project Alpha → Staging.” |
| [Server configuration](skills/hyperboiled-server-configuration/SKILL.md) | “Set staging-api's shared SSH alias to stage-api, then restore its standard alias.” |
| [SSH access review](skills/hyperboiled-ssh-access-review/SKILL.md) | “Which staging hosts are missing from yesterday’s Ansible recap?” |
| [SSH post-quantum audit](skills/hyperboiled-ssh-pq-audit/SKILL.md) | “Why does OpenSSH warn on my laptop but not in CI?” |
| [Guided SSH upgrade and key rotation](skills/hyperboiled-ssh-pq-rotation/SKILL.md) | “Help me rotate this key everywhere it is authorized and verify each host after provisioning.” |
| [Managed SSH access](skills/hyperboiled-ssh-access/SKILL.md) | “Review the managed SSH grants on staging-api.” |
| [Agent onboarding](skills/hyperboiled-agent-onboarding/SKILL.md) | “Resume Agent installation on the server I already added and tell me when it connects.” |
| [SSH troubleshooting](skills/hyperboiled-ssh-troubleshooting/SKILL.md) | “I have a grant on staging-api. Why does my local SSH login fail?” |
| [Project access](skills/hyperboiled-project-access/SKILL.md) | “Check that the project team can use dev and only the approved two people can use prod.” |
| [Server hardening](skills/hyperboiled-server-hardening/SKILL.md) | “Enable key-only SSH and Fail2Ban on staging-api, then verify both.” |
| [Agent maintenance](skills/hyperboiled-agent-maintenance/SKILL.md) | “Update Agent on the staging servers and show the release verified on each host.” |
| [Member offboarding](skills/hyperboiled-member-offboarding/SKILL.md) | “Preview which roles and SSH grants would be affected if we disabled Riley.” |

## Validate

From the source checkout, run `python3 ci/check_pack.py` to validate the MCP configurations, manifests, and skills and generate both archives in `dist/`. Keep the version identical across the three plugin manifests.

After building, use Python 3.11 or newer to run `python3 -B ci/check_native.py --codex codex --claude claude` in a clean local environment to check the packaged components. You can run either client separately. The check reads the Codex catalog and installs the plugin into an isolated Claude configuration.
