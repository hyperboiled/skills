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

Start a new Codex session in your working project. The MCP server appears as `hyperboiled`. For the first CLI login, request inventory and session renewal explicitly.

```sh
codex mcp login hyperboiled --no-browser --scopes inventory.read,offline_access
```

Open the printed URL in your usual browser profile. In the desktop app, select **Authenticate** for the bundled Hyperboiled server. [Codex MCP documentation](https://developers.openai.com/codex/mcp)

After upgrading from a connection labeled **Unverified assistant · Codex**, reload the updated plugin and start sign-in again. If Codex still shows the old connection as authenticated, run `codex mcp logout hyperboiled` locally and then use the login command above. Choose **Create a new connection** for your intended project or organization once. The old connection remains separate in **My account → Connected assistants**.

For later scope changes on the registered Codex connection, choose **Update an existing connection** and keep the same project or organization.

### Claude Code

```sh
claude plugin marketplace add hyperboiled/skills
claude plugin install hyperboiled@hyperboiled
```

Open Claude Code in your working project. Run `/reload-plugins` if the session is already open. In `/mcp`, select the bundled Hyperboiled server and choose **Authenticate**. The bundled server requests inventory access and session renewal. For terminal-only login, use the [standalone configuration](#verify-the-connection). [Claude Code marketplace](https://code.claude.com/docs/en/plugins/create-marketplace) · [Claude Code MCP](https://code.claude.com/docs/en/mcp#authenticate-with-remote-mcp-servers)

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

Start with read access to show inventory. For a requested action that needs another scope, use `whoami` and the live tool catalog to find the missing permission. If the operation is allowed for the current role, ask the account holder to approve only the additional scopes for that task. Keep the existing account, organization or project, and granted scopes. Choose **Update an existing connection** when Hyperboiled offers it. After consent, run `whoami` again, confirm the account, boundary and scopes, and resolve the exact target again before acting.

Use a read-only eligibility check for the requested operation when the catalog provides one. For server creation, call `list_project_groups` with `scope: "servers.create"` in the intended project. On an OAuth challenge, use the client's reconnect action if offered, or name the missing permission and give the supported explicit authorization step below. A role denial needs an authorized resource manager. If the check or operation is unavailable in this client, offer the corresponding Hyperboiled app action.

- **Codex.** If you see **Reconnect MCP server**, choose **Reconnect**. If the client does not offer a scoped prompt, run `codex mcp login hyperboiled --no-browser --scopes inventory.read,offline_access,servers.create`. This example assumes a read-only connection and a request to register servers. Use the actual MCP entry name and include all currently granted scopes plus the additions needed for this task.
- **Claude Code.** The bundled connection uses a fixed read-scope list. For writes, use an editable standalone entry. Keep its verified URL and existing scopes, append the required scopes in `oauth.scopes`, and authenticate it again. If an earlier grant is absent from the picker because the entry has a different OAuth client, ask the account holder to approve a separate connection for the same project or organization.

  For a new standalone entry on public Hyperboiled, this example adds server-creation scope. Use the verified endpoint and scope list for your actual task.

  ```sh
  claude mcp add-json hyperboiled-write '{"type":"http","url":"https://app.hyperboiled.com/api/v1/mcp","oauth":{"scopes":"inventory.read offline_access servers.create"}}'
  claude mcp login hyperboiled-write --no-browser
  ```
- **Cursor and other MCP clients.** Use the existing connection's login or reconnect flow if consent displays the missing permission. If it is unavailable in that client, offer the corresponding Hyperboiled app action or an explicit-scope client that supports it, with the same project or organization.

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
