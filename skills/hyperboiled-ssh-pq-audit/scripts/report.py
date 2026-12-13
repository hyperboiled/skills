"""Render point-in-time SSH observations. Local files only, Python 3.9+."""

import argparse
import collections
import html
import ipaddress
import os
import json
import re
from datetime import datetime, timezone, timedelta
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

PQ_KEX = {"mlkem768x25519-sha256", "sntrup761x25519-sha512",
          "sntrup761x25519-sha512@openssh.com", "mlkem768nistp256-sha256"}
PQ_SIGNATURE = {"ssh-mldsa44-ed25519"}
CLASSICAL_KEX = {
    "curve25519-sha256", "curve25519-sha256@libssh.org",
    "ecdh-sha2-nistp256", "ecdh-sha2-nistp384", "ecdh-sha2-nistp521",
    "diffie-hellman-group1-sha1", "diffie-hellman-group14-sha1",
    "diffie-hellman-group14-sha256", "diffie-hellman-group15-sha512",
    "diffie-hellman-group16-sha512", "diffie-hellman-group17-sha512",
    "diffie-hellman-group18-sha512", "diffie-hellman-group-exchange-sha1",
    "diffie-hellman-group-exchange-sha256",
}
CLASSICAL_SIGNATURE = {"ssh-ed25519", "ssh-rsa", "ssh-dss", "rsa-sha2-256", "rsa-sha2-512",
                       "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com",
                       "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521"}
CHECKS = ("Negotiated key exchange", "Host authentication", "User authentication", "Reviewed key files")
TARGET_FIELDS = {"id", "host", "port", "account"}
OBSERVATION_FIELDS = TARGET_FIELDS | {"observed_at", "session", "key_files", "source", "client_context"}
SESSION_FIELDS = {"host_trust", "kex", "host_signature", "login_completed",
                  "publickey_authenticated", "user_signature"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def parse_json(raw):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON object key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Invalid JSON numeric constant")

    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def check_fields(obj, allowed, label):
    require(isinstance(obj, dict), f"Expected a {label} object")
    require(obj.keys() <= allowed, f"Unsupported field in {label}")


def field(obj, name):
    value = obj.get(name)
    require(isinstance(value, str) and 0 < len(value) <= 255 and value.isprintable()
            and value == value.strip(), f"Missing or invalid {name}")
    return value


def endpoint(host):
    require(isinstance(host, str) and 0 < len(host) <= 254, "Invalid inventory address")
    if "%" in host:
        address, _, scope = host.partition("%")
        require(":" in address and re.fullmatch(r"[a-zA-Z0-9_.-]+", scope), "Invalid IPv6 scope")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        name = host.lower()
        # A final dot suppresses the resolver search path and is part of the target identity.
        labels = name.removesuffix(".")
        require(len(labels) <= 253 and all(
            re.fullmatch(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?", label, re.ASCII)
            for label in labels.split(".")), "Expected a literal inventory address")
        return name


def target_key(row):
    require(isinstance(row, dict), "Expected an inventory or observation object")
    port = row.get("port")
    require(type(port) is int and 1 <= port <= 65535, "Invalid SSH port")
    alias = field(row, "id")
    if alias.startswith(":"):
        require(":" in endpoint(alias), "Invalid IPv6 target ID")
    else:
        require(re.fullmatch(r"[a-zA-Z0-9_\[][a-zA-Z0-9_.:@%\[\]-]*", alias), "Invalid target ID")
    account = field(row, "account")
    require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*\$?", account), "Invalid SSH account")
    return alias, endpoint(field(row, "host")), port, account


def parse_text(text, account):
    require(account, "A text inventory requires --account")
    rows = []
    for line in text.splitlines():
        item = line.partition("#")[0].strip()
        if not item:
            continue
        if item.startswith("["):
            match = re.fullmatch(r"\[([^\]]+)\](?::([0-9]+))?", item)
            require(match is not None, "Invalid bracketed endpoint in text inventory")
            host, port = match.groups()
            require(":" in endpoint(host), "Expected a bracketed IPv6 address")
        elif item.count(":") == 1:
            host, port = item.split(":")
            require(port.isascii() and port.isdigit(), "Invalid port in text inventory")
        else:
            host, port = item, None
        rows.append(dict(id=item, host=host, port=int(port or 22), account=account))
    return rows


def ansible_export(data, account):
    """Read the static output of ansible-inventory --list, never an inventory plugin."""
    require(isinstance(data.get("_meta"), dict), "Expected an Ansible JSON export with _meta")
    variables = data["_meta"].get("hostvars")
    require(isinstance(variables, dict), "Invalid Ansible hostvars")
    hosts = dict.fromkeys(variables)
    graph = {}
    for name, group in data.items():
        if name == "_meta":
            continue
        check_fields(group, {"hosts", "children", "vars"}, "flattened Ansible group")
        group_vars = group.get("vars", {})
        require(isinstance(group_vars, dict) and not any(k.startswith("ansible_") for k in group_vars),
                "Unflattened Ansible connection variables: supply the materialized --list output")
        members = group.get("hosts", [])
        children = group.get("children", [])
        require(isinstance(members, list) and all(isinstance(h, str) for h in members),
                "Expected a flattened Ansible host list")
        require(isinstance(children, list) and all(isinstance(c, str) for c in children),
                "Invalid Ansible child group list")
        for child in children:
            # --list omits the definition of the empty built-in ungrouped group.
            require(child != "_meta" and (child in data or (name == "all" and child == "ungrouped")),
                    "Unresolved Ansible child group: supply a complete static export")
        graph[name] = children
        hosts.update(dict.fromkeys(members))
    try:
        TopologicalSorter(graph).prepare()
    except CycleError:
        raise ValueError("Cycle in Ansible child groups") from None

    rows = []
    for alias in hosts:
        entry = variables.get(alias, {})
        require(isinstance(entry, dict), "Invalid Ansible host entry")
        require(entry.get("ansible_connection", "ssh") in ("ssh", "smart", "paramiko", "paramiko_ssh",
                "ansible.builtin.ssh", "ansible.builtin.paramiko_ssh"), "Expected an SSH inventory connection")
        require(not any(k in entry for k in ("ansible_paramiko_host", "ansible_paramiko_port",
                                             "ansible_paramiko_user")),
                "Supply normalized endpoints for Paramiko-specific inventory settings")
        route_options = ("ansible_ssh_args", "ansible_ssh_common_args", "ansible_ssh_extra_args",
                         "ansible_ssh_executable", "ansible_paramiko_proxy_command")
        require(not any(entry.get(option) for option in route_options),
                "Supply normalized endpoints for inventory entries with custom SSH routing")
        host = ansible_value(entry, "host", alias, endpoint)
        port = ansible_value(entry, "port", 22, ansible_port)
        user = account if account is not None else ansible_value(entry, "user", None, lambda v: v)
        rows.append(dict(id=alias, host=host, port=port, account=user))
    return rows


def ansible_port(value):
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    require(type(value) is int, "Invalid SSH port")
    return value


def ansible_value(entry, name, default, normalize):
    names = (f"ansible_{name}", f"ansible_ssh_{name}")
    values = [normalize(entry[key]) for key in names if key in entry]
    require(len(values) < 2 or values[0] == values[1], "Conflicting Ansible connection aliases")
    return values[0] if values else default


def algorithms(value, kex=False):
    if value is None:
        return "Unknown", "No observation"
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9@._+-]{1,120}", value),
            "Invalid algorithm identifier")
    if value in (PQ_KEX if kex else PQ_SIGNATURE):
        return "Passed", value
    if not kex and value == "ssh-mldsa44-ed25519@openssh.com":
        return "Review", value + " (experimental wire format)"
    if value in (CLASSICAL_KEX if kex else CLASSICAL_SIGNATURE):
        return "Review", value + " (classical)"
    return "Unknown", value + " (needs classification)"


def evaluate(obs):
    if obs is None:
        return "No observation", [("Unknown", "No observation")] * len(CHECKS), False
    stamp = field(obs, "observed_at")
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid ISO observation time") from None
    require(moment.tzinfo is not None and moment <= datetime.now(timezone.utc) + timedelta(minutes=5),
            "Expected an observation time in the past with a UTC offset")
    session = obs.get("session", {})
    check_fields(session, SESSION_FIELDS, "session")
    kex = algorithms(session.get("kex"), True)
    host = algorithms(session.get("host_signature"))
    user = algorithms(session.get("user_signature"))
    trust = session.get("host_trust", "unknown")
    require(trust in ("pinned", "ca-verified", "unknown", "conflict"), "Unknown host trust method")
    verified_host = trust in ("pinned", "ca-verified")
    if trust == "ca-verified":
        host = ("Unknown", "Review the host certificate and CA signatures")
    elif trust == "unknown":
        kex = host = ("Unknown", "Host identity unverified")
    elif trust == "conflict":
        kex = host = ("Unknown", "Conflicting host identity evidence")
    authenticated = session.get("publickey_authenticated")
    require(authenticated is None or type(authenticated) is bool, "Invalid authentication result")
    completed = session.get("login_completed", authenticated is True)
    require(type(completed) is bool and (completed or authenticated is not True),
            "Invalid or inconsistent completed login")
    if not verified_host or authenticated is not True:
        user = ("Unknown", "No verified public-key login")
    files = obs.get("key_files", [])
    require(isinstance(files, list), "Expected a list of reviewed key files")
    findings = []
    for item in files:
        check_fields(item, {"path", "types"}, "key file entry")
        path = field(item, "path")
        values = item.get("types")
        require(values is None or isinstance(values, list), "Invalid list of key types")
        if not values:
            findings.append(("Unknown", path + " (empty or unobserved)"))
            continue
        require(all(v is None or isinstance(v, str) for v in values), "Invalid key type")
        for value, count in collections.Counter(values).items():
            state, detail = algorithms(value) if value is not None else ("Unknown", "unclassified entry")
            if count > 1:
                detail += f" ({count} entries)"
            findings.append((state, f"{path}: {detail}"))
    if findings:
        priority = {"Passed": 0, "Unknown": 1, "Review": 2}
        files_status = max((state for state, _ in findings), key=priority.get)
        file_check = files_status, "; ".join(detail for _, detail in findings)
    else:
        file_check = "Unknown", "No reviewed file"
    context = [moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")]
    for metadata in ("source", "client_context"):
        if metadata in obs:
            context.append(field(obs, metadata))
    return " · ".join(context), [kex, host, user, file_check], verified_host and completed


def assess(targets, observations, incomplete=False):
    require(isinstance(targets, list) and (targets or incomplete),
            "Inventory must contain at least one target or declare incomplete scope")
    require(isinstance(observations, list), "Expected an array of observations")
    for row in targets:
        check_fields(row, TARGET_FIELDS, "target")
    keys = [target_key(row) for row in targets]
    require(len({k[0] for k in keys}) == len(keys), "Use a unique ID per target and account")
    require(len({k[1:] for k in keys}) == len(keys), "Duplicate endpoint/account in inventory")
    by_key = {}
    selected = set(keys)
    for row in observations:
        check_fields(row, OBSERVATION_FIELDS, "observation")
        key = target_key(row)
        require(key in selected and key not in by_key, "Duplicate or unmatched observation")
        by_key[key] = row
    return [(key, *evaluate(by_key.get(key))) for key in keys]


def demo_inputs():
    edge = dict(id="edge-gateway-01", host="198.51.100.46", port=22, account="alice")
    worker = dict(id="ingest-worker-07", host="203.0.113.74", port=22, account="alice")
    observation = dict(edge, observed_at="2024-01-03T11:00:00Z", source="Synthetic demo",
                       session=dict(host_trust="pinned", kex="mlkem768x25519-sha256",
                                    host_signature="ssh-ed25519", publickey_authenticated=True,
                                    user_signature="ssh-ed25519"))
    return [edge, worker], [observation]


def render(rows, unresolved_count=0, partial_inventory=False, *, demo=False):
    counts = collections.Counter(state for _, _, checks, _ in rows for state, _ in checks)
    summary = f"{counts['Passed']} passed · {counts['Review']} review · {counts['Unknown']} unknown"
    scope = "Observed sessions and reviewed key files only. Other accounts, trust paths and future deployments are outside this report."
    verified = sum(verified_session for _, _, _, verified_session in rows)
    coverage = (f"{len(rows)} target/account {'pair' if len(rows) == 1 else 'pairs'} in the report. "
                f"{verified} verified {'session' if verified == 1 else 'sessions'}.")
    layer_counts = []
    for i, label in enumerate(("KEX", "Host signature", "User signature", "Reviewed key files")):
        classified = sum(checks[i][0] != "Unknown" for _, _, checks, _ in rows)
        layer_counts.append(f"{label} {classified}/{len(rows)}")
    classified_scope = "Classified targets by check · " + " · ".join(layer_counts)
    missing = []
    if unresolved_count:
        missing.append(f"{unresolved_count} unresolved inventory {'entry' if unresolved_count == 1 else 'entries'}")
    if partial_inventory:
        missing.append("the full inventory size is unknown")
    warning = "INCOMPLETE INVENTORY – " + ", ".join(missing) + "." if missing else ""
    demo_label = "Demo report · Synthetic data"
    interpretation = (
        "The OpenSSH warning concerns key exchange. "
        "A new login key alone won’t clear it. Host and user signatures are separate "
        "checks of server identity and user login. Unknown means the supplied evidence does not establish a result."
    )
    demo_takeaway = (
        "The gateway used hybrid key exchange and classical signatures for "
        "both the host and the user. We have no session record for the worker."
    )
    lines = ["SSH post-quantum checks"]
    if demo:
        lines.append(demo_label)
    if warning:
        lines.append(warning)
    lines.extend([coverage, summary, classified_scope, scope, interpretation])
    if demo:
        lines.append(demo_takeaway)
    blocks = []
    escape = html.escape
    for (alias, host, port, account), timestamp, checks, _ in rows:
        address = f"[{host}]" if ":" in host else host
        location = f"{account}@{address}:{port}"
        lines.append(f"\n{alias}  {location}  {timestamp}")
        items = []
        for label, (state, detail) in zip(CHECKS, checks):
            lines.append(f"{state:7} {label}: {detail}")
            items.append(f'<tr><th scope="row">{label}</th><td>{escape(detail)}</td>'
                         f'<td><b class="{state.lower()}">{state}</b></td></tr>')
        blocks.append(f'<section><h2>{escape(alias)}</h2><p>{escape(location)} · {escape(timestamp)}</p>'
                      f'<table aria-label="SSH checks"><tbody>{"".join(items)}</tbody></table></section>')
    css = """*{box-sizing:border-box}body{margin:0;background:#091426;color:#ecf5ff;font:18px/1.5 system-ui,sans-serif}
main{max-width:980px;margin:auto;padding:40px 30px}header{color:#a1cce6;font-weight:650}h1{font-size:clamp(32px,5vw,54px);line-height:1.1;margin:24px 0 16px}
h2{font-size:24px;margin:0}p{color:#b4c6d9;margin:6px 0 20px}.counts{font-weight:650;font-size:23px;margin-bottom:12px}
section{padding:24px;background:#102139;border:1px solid #35495e;border-radius:12px;margin:24px 0}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:13px 10px 13px 0;border-top:1px solid #36465c;overflow-wrap:anywhere}td:last-child{text-align:right}
.passed{color:#76e3ba}.unknown{color:#bacbdc}.review{color:#ffd185}small{display:block;color:#c3d3df;margin:0 0 16px}h2,p{overflow-wrap:anywhere}
@media(max-width:620px){main{padding:20px 14px}section{padding:15px}tr{display:grid;grid-template-columns:1fr auto;padding:10px 0;border-top:1px solid #36465c}th,td{border:0;padding:2px}td:nth-child(2){grid-column:1/-1;grid-row:2;font-size:14px}td:last-child{grid-column:2;grid-row:1}}"""
    page = (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            f'<title>SSH post-quantum checks</title><style>{css}</style><main><header>Hyperboiled Skills</header>'
            f'<h1>SSH post-quantum checks</h1>'
            + (f'<p><strong>{demo_label}</strong></p>' if demo else "")
            + (f'<p class="review"><strong>{escape(warning)}</strong></p>' if warning else "")
            + f'<p>{coverage}</p><div class="counts">{summary}</div><small>{classified_scope}</small>'
            f'<p>{interpretation}</p>'
            + (f'<p>{demo_takeaway}</p>' if demo else "")
            + f'{"".join(blocks)}<small>{scope}</small></main></html>')
    return "\n".join(lines), page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--inventory", type=Path, help="Normalized JSON, static Ansible JSON export, or TXT")
    source.add_argument("--demo", action="store_true", help="Render built-in synthetic examples without reading input files")
    parser.add_argument("--account", help="Target login for TXT or override for an Ansible export")
    parser.add_argument("--evidence", type=Path, help="Sanitized observation array; omitted evidence stays unknown")
    parser.add_argument("--html", type=Path, help="Write a standalone local HTML report")
    parser.add_argument("--summary-only", action="store_true", help="Omit per-host details from terminal output")
    parser.add_argument("--unresolved-count", type=int,
                        help="Number of unresolved inventory entries outside the supplied target rows")
    parser.add_argument("--partial-inventory", action="store_true",
                        help="Mark inventory coverage incomplete when the full scope is unknown")
    args = parser.parse_args()
    if args.demo and (args.account is not None or args.evidence is not None
                      or args.unresolved_count is not None or args.partial_inventory):
        parser.error("--demo cannot be combined with --account, --evidence, --unresolved-count or --partial-inventory")
    unresolved_count = args.unresolved_count if args.unresolved_count is not None else 0
    try:
        require(unresolved_count >= 0, "Unresolved count must be nonnegative")
        if args.demo:
            targets, observations = demo_inputs()
        else:
            raw = args.inventory.read_text(encoding="utf-8")
            if args.inventory.suffix.lower() == ".json" or re.match(r"\s*(?:\{|\[\s*[\]{])", raw):
                targets = parse_json(raw)
                if isinstance(targets, dict):
                    targets = ansible_export(targets, args.account)
            else:
                targets = parse_text(raw, args.account)
            observations = parse_json(args.evidence.read_text(encoding="utf-8")) if args.evidence else []
        rows = assess(targets, observations, incomplete=bool(unresolved_count or args.partial_inventory))
        report, page = render(rows, unresolved_count, args.partial_inventory, demo=args.demo)
        if args.html:
            fd = os.open(args.html, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(page)
        print(report.partition("\n\n")[0] if args.summary_only else report)
    except (OSError, ValueError, TypeError) as error:
        parser.exit(2, f"Report error: {error}\n")


if __name__ == "__main__":
    main()
