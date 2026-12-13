"""Read saved Ansible scope and recap files without executing inventory."""

import json
import re
from pathlib import Path


MAX_BYTES = 4 * 1024 * 1024
ALIAS = re.compile(r"[A-Za-z0-9_:\[][A-Za-z0-9_.:@%\[\]-]{0,254}")
RECAP_HEADER = re.compile(r"PLAY RECAP(?:\s+\*+)?")
RECAP_ROW = re.compile(r"\s*(\S+)\s+:\s+(.+)")
COUNTER = re.compile(r"([a-z][a-z0-9_]*)=([0-9]{1,10})")
ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")
TEXT_COUNTERS = {"ok", "changed", "unreachable", "failed", "skipped"}
RUNNER_COUNTERS = {
    "ok": "ok", "changed": "changed", "dark": "unreachable", "failures": "failed",
    "skipped": "skipped", "rescued": "rescued", "ignored": "ignored",
    "processed": "processed",
}


def alias(value) -> str:
    if not isinstance(value, str) or not ALIAS.fullmatch(value):
        raise ValueError("Invalid host alias")
    return value


def read_text(path: Path) -> str:
    try:
        if not path.is_file():
            raise ValueError("Expected a regular artifact file")
        with path.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Artifact exceeds size limit")
        return data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise ValueError("Could not read artifact") from None


def parse_json(raw):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Invalid JSON constant")

    try:
        return json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        raise ValueError("Invalid artifact JSON") from None


def unique_aliases(values):
    names = [alias(value) for value in values]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate host alias")
    return names


def ansible_scope(data):
    metadata = data.get("_meta", {})
    if not isinstance(metadata, dict) or not isinstance(metadata.get("hostvars", {}), dict):
        raise ValueError("Invalid Ansible hostvars")
    names = dict.fromkeys(unique_aliases(metadata.get("hostvars", {})))
    for group, entry in data.items():
        if group == "_meta":
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("hosts", []), list):
            raise ValueError("Invalid Ansible group")
        names.update(dict.fromkeys(unique_aliases(entry.get("hosts", []))))
    return list(names)


def read_scope(path: Path) -> list[str]:
    raw = read_text(path)
    if raw.lstrip().startswith(("{", "[")) or path.suffix.lower() == ".json":
        data = parse_json(raw)
        if isinstance(data, dict):
            names = ansible_scope(data)
        elif isinstance(data, list) and all(isinstance(row, dict) for row in data):
            names = unique_aliases(row.get("id") for row in data)
        else:
            raise ValueError("Invalid scope JSON")
    else:
        names = unique_aliases(line.strip() for line in raw.splitlines() if line.strip())
    if not names:
        raise ValueError("Scope contains no hosts")
    return names


def status(counts):
    if counts.get("unreachable"):
        return "Unreachable"
    if counts.get("failed"):
        return "Failed"
    if counts.get("ignored") or counts.get("rescued"):
        return "Review"
    if counts.get("ok") or counts.get("changed"):
        return "Reported"
    if counts.get("skipped"):
        return "Skipped"
    return "No result"


def runner_recap(data):
    if not isinstance(data, dict) or data.get("event") != "playbook_on_stats":
        raise ValueError("Expected a single Ansible Runner stats event")
    event = data.get("event_data")
    if not isinstance(event, dict) or not (event.keys() & RUNNER_COUNTERS.keys()):
        raise ValueError("Missing Ansible Runner stats")
    hosts = {}
    for source, field in RUNNER_COUNTERS.items():
        counters = event.get(source, {})
        if not isinstance(counters, dict):
            raise ValueError("Invalid Ansible Runner counter map")
        for name, count in counters.items():
            if type(count) is not int or count < 0:
                raise ValueError("Invalid Ansible Runner counter")
            hosts.setdefault(alias(name), {})[field] = count
    return {name: status(counts) for name, counts in hosts.items()}


def text_recap(raw):
    lines = ANSI_COLOR.sub("", raw).splitlines()
    markers = [i for i, line in enumerate(lines) if RECAP_HEADER.fullmatch(line.strip())]
    if len(markers) != 1:
        raise ValueError("Expected a single Ansible play recap")
    result = {}
    for line in lines[markers[0] + 1:]:
        if not line.strip():
            continue
        row = RECAP_ROW.fullmatch(line)
        if row is None:
            raise ValueError("Invalid Ansible recap row")
        name, fields = row.groups()
        name = alias(name)
        if name in result:
            raise ValueError("Duplicate Ansible recap host")
        counts = {}
        for field in fields.split():
            match = COUNTER.fullmatch(field)
            if match is None or match[1] in counts:
                raise ValueError("Invalid Ansible recap counter")
            counts[match[1]] = int(match[2])
        if not TEXT_COUNTERS <= counts.keys():
            raise ValueError("Missing Ansible recap counters")
        result[name] = status(counts)
    if not result:
        raise ValueError("Ansible recap contains no rows")
    return result


def read_recap(path: Path) -> dict[str, str]:
    raw = read_text(path)
    if raw.lstrip().startswith(("{", "[")) or path.suffix.lower() == ".json":
        return runner_recap(parse_json(raw))
    return text_recap(raw)
