"""Convert one literal static Ansible inventory to offline SSH audit target rows."""

import argparse
import json
import re
import shlex
import sys
from functools import lru_cache
from pathlib import Path

# Keep installed skill directories read-only during normal use.
sys.dont_write_bytecode = True
from report import endpoint, target_key


FIELDS = ("ansible_host", "ansible_port", "ansible_user")
GROUP = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
USER = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*\$?")


class InventoryError(ValueError):
    """Only fixed, non-sensitive diagnoses belong in this exception."""


def require(condition, message):
    if not condition:
        raise InventoryError(message)


def hostname(value):
    try:
        return endpoint(value)
    except ValueError:
        raise InventoryError("Unsupported host name, expression or range.") from None


def merge(variables, name, value):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name),
            "Invalid inventory variable name.")
    require(type(value) in (str, int, float, bool) and
            not any(token in str(value) for token in ("{{", "{%", "{#")),
            "Complex or templated inventory variable.")
    if name == "ansible_connection" and value == "ssh":
        return
    if name not in FIELDS:
        require(not name.startswith("ansible_") or name in {
            "ansible_password", "ansible_ssh_pass", "ansible_become_password",
            "ansible_private_key_file", "ansible_ssh_private_key_file", "ansible_python_interpreter",
        }, "Unsupported Ansible connection or precedence variable.")
        return
    if name == "ansible_port":
        require(re.fullmatch(r"[0-9]{1,5}", str(value)) and 1 <= int(value) <= 65535,
                "Invalid literal SSH port.")
        value = int(value)
    elif name == "ansible_user":
        require(isinstance(value, str) and USER.fullmatch(value) and len(value) <= 255,
                "Invalid literal SSH account.")
    else:
        value = hostname(value)
    require(name not in variables or variables[name] == value, "Conflicting endpoint variables.")
    variables[name] = value


def ini_host(token):
    # An unbracketed IPv6 address is a literal with no port suffix.
    if token.startswith("["):
        match = re.fullmatch(r"\[([a-fA-F0-9:]+)\]:(\d+)", token)
        require(match and ":" in match[1], "Invalid bracketed endpoint or host range.")
        return match[1], match[2]
    if token.count(":") == 1:
        return token.split(":", 1)
    return token, None


class Inventory:
    def __init__(self):
        self.parents = {}
        self.group_vars = {}
        self.host_vars = {}
        self.memberships = {}
        self.group("all")

    def group(self, group):
        require(isinstance(group, str) and GROUP.fullmatch(group) and group not in
                {"ungrouped", "plugin", "_meta"}, "Unsupported group or plugin inventory.")
        self.parents.setdefault(group, set())
        self.group_vars.setdefault(group, {})

    def host(self, alias, group):
        hostname(alias)
        self.memberships.setdefault(alias, set()).add(group)
        return self.host_vars.setdefault(alias, {})

    def rows(self, scope, override, host):
        require(scope in self.parents, "Unknown inventory group.")
        if override is not None:
            merge({}, "ansible_user", override)
        visiting = set()

        @lru_cache(maxsize=None)
        def ancestors(group):
            require(group not in visiting, "Cycle in group membership.")
            visiting.add(group)
            lineage = {group, "all"}
            for parent in self.parents[group]:
                lineage.update(ancestors(parent))
            visiting.remove(group)
            return lineage

        for group in self.parents:
            ancestors(group)
        rows = []
        seen = set()
        for alias, direct in self.memberships.items():
            groups = set.union(*(ancestors(group) for group in direct))
            if scope not in groups or (host is not None and host != alias):
                continue
            values = dict(self.host_vars[alias])
            if override is not None:
                values["ansible_user"] = override
            for field in FIELDS:
                if field in values:
                    continue
                sources = {g for g in groups if field in self.group_vars[g]}
                # Parent variables yield to their descendants. Never guess which
                # of two independent groups the owner's tooling would prioritize.
                shadowed = {g for child in sources for g in ancestors(child) if g != child}
                choices = {self.group_vars[g][field] for g in sources - shadowed}
                require(len(choices) <= 1, "Conflicting group endpoint settings.")
                if choices:
                    values[field] = choices.pop()
            require("ansible_user" in values, "Missing SSH account. Supply --account.")
            row = dict(id=f"[{alias}]" if alias.startswith(":") else alias,
                       host=values.get("ansible_host", hostname(alias)),
                       port=values.get("ansible_port", 22), account=values["ansible_user"])
            identity = target_key(row)[1:]
            require(identity not in seen, "Duplicate endpoint and account.")
            seen.add(identity)
            rows.append(row)
        require(rows, "No hosts matched the selected scope.")
        return rows


def parse_ini(raw):
    inventory = Inventory()
    group, kind = "all", "hosts"
    children = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        header = re.fullmatch(r"\[([\w.-]+)(?::(children|vars))?\]\s*(?:[#;].*)?", line)
        if header:
            group, kind = header[1], header[2] or "hosts"
            inventory.group(group)
            continue
        if kind == "vars":
            name, sep, remainder = line.partition("=")
            values = shlex.split(remainder, comments=True)
            require(sep and len(values) == 1, "Expected a literal group variable.")
            merge(inventory.group_vars[group], name.strip(), values[0])
            continue
        words = shlex.split(line, comments=True)
        require(words, "Expected an inventory entry.")
        if kind == "children":
            require(len(words) == 1, "Invalid child group reference.")
            children.append((group, words[0]))
            continue
        alias, port = ini_host(words[0])
        variables = inventory.host(alias, group)
        if port is not None:
            merge(variables, "ansible_port", port)
        for assignment in words[1:]:
            name, sep, value = assignment.partition("=")
            require(sep, "Expected literal host variable assignments.")
            merge(variables, name, value)
    for parent, child in children:
        require(child in inventory.parents and child != "all", "Invalid child group reference.")
        inventory.parents[child].add(parent)
    return inventory


def parse_yaml(raw):
    try:
        import yaml
    except ImportError:
        raise InventoryError("Static YAML requires PyYAML.") from None

    class LiteralLoader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            event = self.peek_event()
            require(not getattr(event, "anchor", None) and not getattr(event, "tag", None),
                    "Unsupported YAML anchor, alias or explicit tag.")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            keys = [self.construct_object(key) for key, _ in node.value]
            require(all(isinstance(key, str) for key in keys) and len(set(keys)) == len(keys),
                    "Duplicate or non-string YAML mapping key.")
            return super().construct_mapping(node, deep)

    try:
        data = yaml.load(raw, Loader=LiteralLoader)
    except yaml.YAMLError:
        raise InventoryError("Invalid literal YAML inventory.") from None
    inventory = Inventory()

    def mapping(value):
        require(value is None or isinstance(value, dict), "Expected an inventory mapping.")
        return {} if value is None else value

    def visit(groups, parent=None):
        for name, body in mapping(groups).items():
            inventory.group(name)
            if parent is not None:
                require(name != "all", "Invalid child group reference.")
                inventory.parents[name].add(parent)
            body = mapping(body)
            require(set(body) <= {"hosts", "vars", "children"}, "Unknown YAML inventory directive.")
            for key, value in mapping(body.get("vars")).items():
                merge(inventory.group_vars[name], key, value)
            for alias, hostvars in mapping(body.get("hosts")).items():
                variables = inventory.host(alias, name)
                for key, value in mapping(hostvars).items():
                    merge(variables, key, value)
            visit(body.get("children"), name)

    visit(data)
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--format", choices=("ini", "yaml"), help="Default: YAML for .yml/.yaml, else INI")
    parser.add_argument("--group", default="all", help="Include this literal group and its children")
    parser.add_argument("--host", help="Select one exact inventory hostname or alias within the group")
    parser.add_argument("--account", help="Override the SSH account for all selected hosts")
    args = parser.parse_args()
    try:
        path = args.inventory
        require(path.is_file() and path.stat().st_size <= 4 * 1024 * 1024,
                "Expected one static inventory file of at most 4 MiB.")
        require(not any((path.parent / name).exists() for name in ("group_vars", "host_vars")),
                "External group_vars or host_vars require resolved owner input.")
        raw = path.read_text(encoding="utf-8-sig")
        require(not raw.lstrip().startswith("#!"), "Executable inventory is unsupported.")
        form = args.format or ("yaml" if path.suffix.lower() in (".yaml", ".yml") else "ini")
        inventory = parse_yaml(raw) if form == "yaml" else parse_ini(raw)
        rows = inventory.rows(args.group, args.account, args.host)
    except (OSError, ValueError, RecursionError, TypeError, OverflowError) as error:
        reason = str(error) if isinstance(error, InventoryError) else "Cannot read this literal inventory."
        parser.exit(2, f"{reason} Use an owner-provided flattened inventory export.\n")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
