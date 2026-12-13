---
name: hyperboiled-ssh-access-review
description: Use when a team wants to check which hosts an Ansible run missed during SSH key rotation or contractor offboarding, or compare saved SSH access records with their inventory. Works offline from existing files.
---

# Which servers still need a follow-up?

> We removed a contractor’s SSH key. Did yesterday’s Ansible run cover every staging host? Give me a handoff for the next shift.

Compare the intended scope with the saved run, then separate deployment gaps from key evidence. Lead with the number of expected hosts, the gaps and the next decision. If the operator has no per-key records, answer the coverage question on its own. Never turn a successful recap into a claim that a key is gone.

## Try it locally

From the skill directory, Python 3.10+ can produce a standalone report for four fictional hosts. No account or Ansible installation is required.

```sh
python3 -B scripts/review.py --demo --html demo.html
```

For a real handoff, use a new report filename and operator-approved paths. If data must stay local, give the operator the command to run outside any cloud assistant. Keep the files, host names and report on their device. The helper prints aggregate counts only. Open the HTML locally for the named hosts and their follow-up items.

```sh
python3 -B scripts/review.py --inventory inventory.json --recap run.txt --html coverage.html
```

- **Inventory** – a saved Ansible JSON list export, the audit skill’s normalized JSON array with unique host IDs, or a text list with one alias per line. Use the intended target scope before the run. A list derived from the recap would hide missing hosts. Match aliases exactly.
- **Run** – a saved text log ending in one standard `PLAY RECAP`, or one Ansible Runner `playbook_on_stats` event JSON. Use a single deployment. The helper reads these files as data. It never executes a playbook, inventory plugin or connection.
- **Optional records** – add `--records tracker.csv` for one existing Hyperboiled rotation or offboarding export. You can also omit `--recap` and check just the records against inventory. Inputs are UTF-8, up to 4 MiB each. Exclude credentials and raw key material.

## Read the result

- **Reopen** – a recorded replacement failed, the old fingerprint remained or the old key still worked. A manually entered decision cannot override these checks.
- **Pending** – a host was missing, unreachable, skipped, failed or needs review. When a tracker is supplied, incomplete rows and missing host records also stay open. An unknown owner means the handoff lacks a usable owner label.
- **Recap only** – the run reported work. An individual SSH task may still have been skipped.
- **Recorded** – the supplied rows contain the expected checks. Verify scope, timing and evidence references before closing. A row documents a claim about one account at one time. It cannot establish complete key or account coverage.

Keep out-of-scope counts visible. Ask for the intended inventory if aliases or target groups disagree. For a live managed grant use `hyperboiled-ssh-access` only when requested. See the [Hyperboiled setup guide](https://hyperboiled.com/get-started.md) for that separate workflow.
