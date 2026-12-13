---
name: hyperboiled-ssh-pq-audit
description: Use when a developer sees an OpenSSH post-quantum warning or wants to audit SSH readiness for their own hosts using existing session records, authorized keys, certificate trust, or an Ansible, text, or Hyperboiled inventory.
---

# Audit SSH post-quantum readiness

> My laptop shows “connection is not using a post-quantum key exchange algorithm” but CI is silent. Do I need to rotate my login key?

Start with the distinction the user needs. The warning concerns key exchange for that session. It alone gives no reason to replace a login key. Silence in CI cannot establish what it negotiated. Compare observed sessions separately and identify any missing evidence.

Try the offline example from this skill directory with Python 3.10 or later.

```sh
python3 -B scripts/report.py --demo --html demo.html
```

For a real local run, add `--summary-only` to omit the host rows from standard output. The HTML still contains host details. The demo contrasts a hybrid exchange with classical signatures and a second host with no observations. Use it without an account or access to servers.

Answer two distinct questions for each endpoint and Linux account. What protected the observed connection? What other keys, certificates or authentication paths could the configuration permit? Hybrid key exchange protects session confidentiality against collection for future decryption. Host signatures authenticate the server and user signatures authenticate a login. Evidence for one answers only that question.

## Select the inventory

- **Static Ansible YAML or INI, or a trusted static export.** Reuse the static parsing rules in `hyperboiled-server-import` through the preview only. Resolve the requested groups, children, inherited literal variables and host overrides. For host ranges or inputs with external variables, use the owner's flattened static export. Preserve the alias, effective `ansible_host` (defaults to the alias), `ansible_port` (defaults to 22), and intended account. Use `ansible_user` when it is the requested account. An already materialized inventory export may supply these in `_meta.hostvars`. Parse data without running inventory scripts, plugins, templates, lookups, SSH options or embedded commands. For unresolved expressions, precedence conflicts or dynamic sources, accept a sanitized static export from the owner. Count unresolved entries explicitly.
- **Plain text.** Accept one host per line, optionally with a port. Use brackets around IPv6 with a port. Supply the intended account. For aliases, distinct accounts or other unambiguous text layouts, normalize to JSON. Clarify ambiguous rows.
- **Hyperboiled.** Use `hyperboiled-inventory` with the selected connection and granted `inventory.read`. Check the live tool catalog, `whoami`, organization, project binding and exact group membership. Follow pagination to the end or mark it incomplete. Use the advertised endpoint-bearing read when available. Preserve matched server IDs. A name without a verified endpoint is an unresolved target. For native setup use the [Hyperboiled setup guide](https://hyperboiled.com/get-started.md). An inventory record or heartbeat supplies no SSH algorithms. Existing Discovery observations can identify some installed keys for a particular account and snapshot. A managed grant describes intended access. Report missing session, trust, certificate or authorization-store evidence as unknown. Do not start Discovery, import records, change access or request write scopes for this audit.

Analyze supplied artifacts offline by default. A cloud AI service cannot guarantee local-only processing. For sensitive raw data, run the local helper yourself and share only a reviewed, sanitized summary, or use an approved local environment. Inventory identifies candidates. Collect additional observations only for explicitly owned or authorized endpoints and accounts using an established, host-verified administrative connection or an owner-provided export. Never scan a subnet, try credentials, open connections to unknown endpoints, accept a new host key for the audit, run commands from inventory, or change SSH settings. Stop collection for an identity mismatch and preserve the row with the discrepancy.

## Gather only the evidence needed

Keep the exact endpoint, port, account, client context, observation time and a short source reference with each observation. Separate bastion hops and distinct sessions. Use algorithms, counts, abbreviated references and restriction summaries in reports. Keep raw logs, key blobs, comments, private keys, credentials and unrelated identities out of reports and shared inputs.

| Question | Read-only evidence and interpretation |
| --- | --- |
| Which KEX and host signature did the peers select? | Read the final `kex: algorithm:` and `kex: host key algorithm:` from an existing successful client trace. In an established interactive OpenSSH session that supports it, enter `~I` at the start of a line and use the fields available there. Attribute selections only to the matching endpoint and exchange. Separate supported (`ssh -Q kex`, `ssh -Q sig` on that binary), configured (effective client/server settings) and offered (handshake proposal) from selected algorithms. A banner, cipher or fingerprint hash supplies no selection. |
| Did this client verify the intended host? | Match the client's successful host-verification result to a previously trusted pin or host CA for the exact effective name, port or `HostKeyAlias`. For an approved local trust file, `ssh-keygen -F '[edge.example]:2222' -l -f known_hosts` also finds hashed entries. Check the effective user/global trust sources and revocations. A stored entry alone, first-use acceptance or a server-advertised key cannot establish verified identity for that observation. Mark missing or conflicting trust explicitly. |
| Which user signature actually authenticated? | In the same trace, match `sign_and_send_pubkey: signing using` to the successful public-key factor for that account and the completed authentication. A multi-factor login may have more than one successful factor. A key offer, a preliminary "Server accepts key", and `server-sig-algs` are insufficient. If a password or keyboard-interactive method alone completed the login, record that method and mark the user signature inapplicable. If the method or algorithm is missing, record unknown. |
| Which keys could authorize that account? | Use operator-supplied effective daemon configuration for the running service, including its startup config, includes and relevant `Match` context. From the established administrative session, an authorized operator can use `sshd -T -C user=ops,host=client.example,addr=192.0.2.10,laddr=192.0.2.20,lport=22` with the actual client/server values. Read every effective `AuthorizedKeysFile` for the account as permitted. Parse options and quoted fields with OpenSSH-aware tooling. Retain key types, counts and restrictions such as source or forced-command constraints. Account for `PubkeyAuthentication`, `PubkeyAcceptedAlgorithms`, `AuthenticationMethods` and revocations. Record an `AuthorizedKeysCommand` or external provider as a separate source requiring owner evidence. Never invoke it for discovery. A missing file, unreadable store, or single-file sample leaves coverage partial. An installed key is evidence of material, and its actual use requires a login observation. |
| Which CA and restrictions apply? | For a public certificate, `ssh-keygen -L -f example-cert.pub` identifies host/user purpose, subject key, signing CA and signature algorithm, principals, validity, critical options and extensions. Check the subject's signature and the CA signature separately. Bind a host certificate to the client's trusted `@cert-authority` match and expected hostname. For a user certificate check the server's `TrustedUserCAKeys` or a scoped `cert-authority` entry in an effective authorized-key source, plus applicable principal restrictions (file, command or entry options), validity at the observation time, allowed CA signature algorithms and revocation. Keep provider commands unevaluated. A certificate on disk shows issuance only. Record missing policy, trust or acceptance independently. A classical signer remains a classical dependency even for a hybrid subject. |

## Classify by exact algorithm and evidence

- **Transport.** `mlkem768x25519-sha256`, `sntrup761x25519-sha512` and `sntrup761x25519-sha512@openssh.com` are hybrid PQ/classical KEX. The two SNTRUP names denote the same construction. The hybrid ML-KEM/P-256 identifier is `mlkem768nistp256-sha256`. Standalone Curve25519, NIST ECDH and finite-field DH are classical. A configured hybrid plus an observed classical selection means classical KEX for that exchange. Another client or policy can select differently.
- **Signatures.** OpenSSH 10.6 enables the unqualified hybrid signature `ssh-mldsa44-ed25519` (certificate subject type `ssh-mldsa44-ed25519-cert`). OpenSSH 10.4 introduced the earlier, opt-in `ssh-mldsa44-ed25519@openssh.com` experiment. Record it as experimental and incompatible with the 10.6 format. Portable 10.6p2 added the hybrid algorithm to the allowed CA signature defaults. Check each deployed build and effective `CASignatureAlgorithms` policy. Plain Ed25519, ECDSA, RSA and their hardware-backed classical variants remain classical. An `ssh-rsa` public-key record alone cannot distinguish an RSA/SHA-2 signature from RSA/SHA-1.
- **Unknowns.** Keep unrecognized identifiers and their source for review against the implementation's matching release documentation. Report hybrid or classical only for a recognized algorithm in its proper role. Report experimental separately. Capabilities, configured fallback keys and observed use have separate counts.

## Produce the report

For the optional offline renderer use one file pair per inventory scope. Normalize hosts to a JSON array with a unique row `id` (alias or stable ID), literal `host`, integer `port` and `account`. Give each account its own row and distinct ID. Supply one observation per matched row with the same four fields, `observed_at`, and the available `session` fields: `kex`, `host_signature`, `host_trust` (`pinned`, `ca-verified`, `conflict` or `unknown`), `login_completed`, `publickey_authenticated` and `user_signature`. Include reviewed file summaries as `key_files: [{"path":".ssh/authorized_keys","types":["ssh-ed25519"]}]`. Omit unobserved values. Never combine observations from different sessions to fill gaps. Set `pinned` or `ca-verified` only for an observed check against the intended trust source. Set `login_completed` only for a completed login bound to this endpoint and account. A completed public-key login also establishes this when `publickey_authenticated` is true. The report counts verified sessions with both host verification and completed login. Each check shows how many included targets have a classified result.

Run the helpers from this skill's directory with Python 3.10 or later. For a literal Ansible inventory, use `python3 scripts/inventory.py --inventory staging.ini --group staging --account ops > targets.json`. Static YAML needs PyYAML. For dynamic inventory, request an owner-produced static JSON export. Treat any normalization error as blocking for that input.

For a text list, put one hostname per line in `hosts.txt`. This example uses one host named `edge.example` on port 22, the account `ops`, an existing client trace and a local copy of that account's authorized keys. Set the timestamp to the time of the observation. Supply `--pinned-host` only when the expected host key was independently enrolled before that session.

```sh
python3 scripts/observe.py --id edge.example --host edge.example --port 22 --account ops \
  --observed-at 2026-12-01T10:00:00Z --trace edge.log --pinned-host \
  --key-file edge.authorized_keys > observations.json
python3 scripts/report.py --inventory hosts.txt --account ops --evidence observations.json --html report.html
```

The observer reads local files. Keep the unredacted input local, retain the account/endpoint binding markers, and publish only the reviewed output. The key-file argument is optional. For multiple hosts combine the per-host JSON arrays into one array with one record per target ID, endpoint, port and account. Use separate reports for distinct session snapshots of the same target. Review certificates, MFA and unsupported trace forms manually.

For normalized JSON or an Ansible JSON export:

```sh
python3 scripts/report.py --inventory targets.json --evidence observations.json --html report.html
```

Use absolute input and output paths when working from another directory. The helper also accepts a one-endpoint-per-line text inventory with `--account` and prints a text summary. For a partial inventory supply `--unresolved-count N` if the number missing is known, or `--partial-inventory` if unknown. Add manual findings for certificate policy and revocation, external stores and additional sessions.

Example report excerpt for `staging / ops`, two selected targets and one verified session:

| Target | Observed KEX | Host signature / trust | User login | Authorized keys / CA coverage |
| --- | --- | --- | --- | --- |
| edge.example:22 | Hybrid · ML-KEM/X25519 | Classical · Ed25519 / pinned | Classical · Ed25519 accepted | One classical key in one file. Other sources unverified. |
| batch.example:22 | Unknown | Unknown | Unknown | Inventory only. No account evidence. |

State the scope, time, sources, target count, verified-session count, unresolved rows and per-layer denominators. In the example, one of two targets has session evidence and one of one observed sessions used hybrid KEX. Prioritize observed classical KEX for session confidentiality, then identify classical authentication or CA dependencies and the smallest missing observation for each gap. Any configuration or key changes require a separate request.
