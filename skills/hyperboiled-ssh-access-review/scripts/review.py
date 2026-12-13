"""Compare a saved inventory with one Ansible run and optional SSH review records."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape
from io import StringIO
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from ansible_recap import alias, read_scope, read_recap, read_text


ROTATION = ("New key works", "Old fingerprint after deploy", "Old key rejected")
OFFBOARDING = ("Key owner", "Public-key fingerprint (SHA256)", "Removal status")
ACCOUNT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,253}\$?")
GAPS = {"Missing", "Unreachable", "Failed", "Review", "Skipped", "No result"}


def rotation_result(row):
    works, present, rejected = (row[k].casefold() for k in ROTATION)
    failures = [text for value, bad, text in (
        (works, "no", "replacement failed"),
        (present, "present", "old fingerprint present"),
        (rejected, "no", "old key still accepted"),
    ) if value == bad]
    if failures:
        return "Reopen", ", ".join(failures)
    missing = [label for value, good, label in (
        (works, "yes", "replacement login"),
        (present, "absent", "old fingerprint check"),
        (rejected, "yes", "old key rejection"),
    ) if value != good]
    if missing:
        return "Pending", "Missing evidence for " + ", ".join(missing)
    return "Recorded", "Three checks recorded"


def recorded_time(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return len(value) > 10 and stamp <= datetime.now(timezone.utc)
    except (ValueError, OverflowError):
        return False


def removal_result(row):
    gaps = []
    if row["Key owner"].casefold() in {"", "unknown", "unclaimed", "n/a", "-", "?"}:
        gaps.append("Unknown owner")
    if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}=?", row["Public-key fingerprint (SHA256)"]):
        gaps.append("Check fingerprint")
    if row["Removal status"].casefold() not in {"confirmed", "removal confirmed"}:
        gaps.append("Removal unconfirmed")
    if not row.get("Evidence or reference") or not recorded_time(row.get("Verified at (UTC)", "")):
        gaps.append("Check time or reference")
    return ("Pending", " · ".join(gaps)) if gaps else ("Recorded", "Removal recorded")


def records_from(text):
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    names = [name.strip() for name in next(reader, [])]
    if not {"Host", "Linux account"} <= set(names) or len(set(names)) != len(names):
        raise ValueError("Check CSV headers for missing or duplicate columns.")
    rotation = set(ROTATION) <= set(names)
    if rotation == (set(OFFBOARDING) <= set(names)):
        raise ValueError("Supply one rotation or offboarding export.")
    by_host = defaultdict(list)
    for num, values in enumerate(reader, 2):
        if not any(cell.strip() for cell in values):
            continue
        if len(values) != len(names):
            raise ValueError(f"Check column count in CSV record {num}.")
        row = dict(zip(names, (v.strip() for v in values)))
        if not ACCOUNT.fullmatch(row["Linux account"]):
            raise ValueError(f"Check Linux account in CSV record {num}.")
        state, reason = rotation_result(row) if rotation else removal_result(row)
        by_host[alias(row["Host"])].append((num, row["Linux account"], state, reason))
    if not by_host:
        raise ValueError("No review records found.")
    return by_host


def demo():
    hosts = ["edge-gateway-01", "ingest-worker-07", "payments-db-01", "backup-relay-02"]
    run = {hosts[0]: "Reported", hosts[1]: "Reported", hosts[3]: "Unreachable"}
    records = records_from(
        "Host,Linux account,New key works,Old fingerprint after deploy,Old key rejected,Decision\n"
        "edge-gateway-01,alice,Yes,Absent,Yes,Closed\n"
        "ingest-worker-07,alice,Yes,Present,Unknown,Closed\n"
        "backup-relay-02,alice,Unknown,Unknown,Unknown,Pending\n"
    )
    return hosts, run, records


def render(hosts, run, records, synthetic):
    rows = []
    counts = Counter()
    for name in hosts:
        result = run.get(name, "Missing") if run is not None else "No recap"
        findings = records.get(name, []) if records is not None else []
        items = []
        if result in GAPS:
            counts["gap"] += 1
            if result == "Review":
                items.append("Ignored or rescued task")
        if not findings:
            items.append("Missing access record" if records is not None else "No per-key evidence")
        for number, account, outcome, reason in findings:
            label = f"{outcome} – " if len(findings) > 1 else ""
            items.append(f"{account} · Row {number} · {label}{reason}")
        if any(r[2] == "Reopen" for r in findings):
            state = "Reopen"
        elif result in GAPS or any(r[2] == "Pending" for r in findings) or (records is not None and not findings):
            state = "Pending"
        elif records is None:
            state = "Recap only"
        else:
            state = "Recorded"
        counts[state] += 1
        detail = "<br>".join(escape(item) for item in items)
        cells = (f"<th scope='row'>{escape(name)}</th><td>{escape(result)}</td>"
                 f"<td><strong class='{state.split()[0]}'>{state}</strong></td><td>{detail}</td>")
        rows.append((["Reopen", "Pending", "Recap only", "Recorded"].index(state), f"<tr>{cells}</tr>"))
    extra = (set(run or {}) | set(records or {})) - set(hosts)
    stats = [("Expected hosts", len(hosts))]
    if run is not None:
        stats.extend([("Run gaps", counts["gap"]), ("Missing from run", len(set(hosts) - set(run)))])
    if records is not None:
        stats.extend([("Reopen", counts["Reopen"]), ("Pending", counts["Pending"])])
    if extra:
        stats.append(("Outside scope", len(extra)))
    title = "SSH access review" if records is not None else "Ansible coverage review"
    label = "Synthetic demo" if synthetic else "Local report"
    summary = " · ".join(f"{k} {n}" for k, n in stats)
    if records is not None:
        tiles_data = [("Expected hosts", len(hosts)), ("Reopen", counts["Reopen"]),
                      ("Pending", counts["Pending"]), ("Recorded", counts["Recorded"])]
    else:
        tiles_data = [("Expected hosts", len(hosts)), ("Reported", counts["Recap only"]),
                      ("Missing", len(set(hosts) - set(run))),
                      ("Other run gaps", counts["gap"] - len(set(hosts) - set(run)))]
    tiles = "".join(f"<div><b>{n}</b>{k}</div>" for k, n in tiles_data)
    body = "".join(row for _, row in sorted(rows, key=lambda pair: pair[0]))
    scope = ("No run supplied. Review the saved records against the intended change."
             if run is None else "Reported means Ansible recorded work on this host. It cannot confirm key removal.")
    if synthetic:
        scope = "Ansible reported work on ingest-worker-07. The tracker says Closed, but the old fingerprint is still there."
    evidence = ("Row numbers count the CSV header as 1. "
                "Check the run and record dates before closing a ticket."
                if records is not None else "No key records supplied. This view only checks run coverage.")
    outside = (f"<aside>Results outside the inventory ({len(extra)}). "
               "Check the scope and aliases before relying on these totals.</aside>" if extra else "")
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title} · {label}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#091426;color:#ECF5FF;font:16px/1.5 system-ui,sans-serif}}
main{{margin:auto;max-width:1200px;padding:48px 26px}}header{{color:#8edbff;font-weight:650}}
h1{{font-size:clamp(32px,5vw,52px);letter-spacing:-.04em;line-height:1.04;margin:22px 0 16px}}
p,footer,td:nth-child(2){{color:#b4c6d9}}section{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:32px 0}}
section div{{padding:16px 20px;background:#102139;border:1px solid #2f4862;border-radius:12px;color:#b4c6d9}}
b{{display:block;font-size:30px;color:#ecf5ff}}table{{border-collapse:collapse;width:100%;margin-bottom:20px}}
th,td{{text-align:left;padding:16px 12px;border-bottom:1px solid #2f4862;overflow-wrap:anywhere;vertical-align:top}}
thead{{color:#9cb9d0;font-size:14px}}.Reopen{{color:#ff93a1}}.Pending,aside{{color:#ffd185}}.Recorded{{color:#74ddb3}}
footer{{font-size:14px}}@media(max-width:760px){{section{{grid-template-columns:repeat(2,1fr)}}section div{{padding:14px}}main{{padding:22px 14px}}thead{{position:absolute;clip-path:inset(100%);width:1px;overflow:hidden}}
tr{{display:grid;grid-template-columns:1fr auto;border-top:1px solid #2f4862;padding:12px 0}}td,th{{border:0;padding:4px 0}}
td:nth-child(2),td:last-child{{grid-column:1/-1}}td:nth-child(3){{grid-row:1;grid-column:2}}td:nth-child(2)::before{{content:"Ansible · "}}}}
</style><main><header>Hyperboiled Skills · {label}</header><h1>{title}</h1><p>{scope}</p>
<section>{tiles}</section>{outside}
<table aria-label="Review by inventory host"><thead><tr><th>Host</th><th>Ansible</th><th>Review</th><th>Evidence and follow-up</th></tr></thead>
<tbody>{body}</tbody></table><footer>{evidence}
Only supplied records are covered. No live checks were performed.</footer></main></html>"""
    return f"{label} · {summary}", page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Use four synthetic hosts")
    source.add_argument("--inventory", type=Path, help="Inventory JSON export or host list")
    parser.add_argument("--recap", type=Path, help="One saved play recap or Runner stats event")
    parser.add_argument("--records", type=Path, help="Existing offboarding or rotation CSV")
    parser.add_argument("--html", required=True, type=Path, help="New local report")
    args = parser.parse_args()
    if args.demo and (args.recap or args.records):
        parser.error("The demo uses synthetic inputs only.")
    if not args.demo and not (args.recap or args.records):
        parser.error("Use --demo alone or --inventory with --recap, --records or both.")
    try:
        if args.demo:
            inputs = demo()
        else:
            inputs = (read_scope(args.inventory), read_recap(args.recap) if args.recap else None,
                      records_from(read_text(args.records)) if args.records else None)
        summary, page = render(*inputs, args.demo)
        fd = os.open(args.html, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(page)
    except FileExistsError:
        parser.error("Choose a new report filename.")
    except (csv.Error, UnicodeError, OSError):
        parser.error("Check file permissions, UTF-8 encoding and CSV quoting.")
    except ValueError as exc:
        parser.error(str(exc))
    print(summary)


if __name__ == "__main__":
    main()
