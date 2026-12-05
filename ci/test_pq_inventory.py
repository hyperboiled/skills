"""Offline contract of the static inventory converter."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "hyperboiled-ssh-pq-audit"
          / "scripts" / "inventory.py")
HAS_YAML = importlib.util.find_spec("yaml") is not None


class StaticInventoryTest(unittest.TestCase):
    def convert(self, inventory, *options, suffix=".ini", adjacent_vars=False):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ("inventory" + suffix)
            path.write_text(inventory, encoding="utf-8")
            if adjacent_vars:
                (path.parent / "host_vars").mkdir()
            return subprocess.run([sys.executable, "-B", str(SCRIPT), "--inventory", str(path),
                                   *options], text=True, capture_output=True, check=False)

    def assert_rejected(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("flattened", result.stderr)
        self.assertNotIn("sensitive-example", result.stderr)

    def test_scoped_ini_inherits_vars_and_omits_secrets(self):
        inventory = """[all:vars]
ansible_user=ops
private_note=sensitive-example
[prod:vars]
ansible_port=2201
[web]
edge ansible_host=192.0.2.1
v6 ansible_host=2001:db8::1 ansible_port=2022 ansible_user=deploy
[prod:children]
web
[other]
excluded.example
"""
        result = self.convert(inventory, "--group", "prod")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            {"id": "edge", "host": "192.0.2.1", "port": 2201, "account": "ops"},
            {"id": "v6", "host": "2001:db8::1", "port": 2022, "account": "deploy"},
        ])

    def test_literal_ini_and_account_override(self):
        result = self.convert("edge.example:2022 ansible_user=ops\n", "--account", "worker")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            {"id": "edge.example", "host": "edge.example", "port": 2022, "account": "worker"}])

    def test_exact_host_inside_group_produces_renderer_compatible_ipv6_target(self):
        data = "[web]\n::1\nedge.example\n[db]\nstore.example\n"
        result = self.convert(data, "--group", "web", "--host", "::1", "--account", "ops")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            {"id": "[::1]", "host": "::1", "port": 22, "account": "ops"}])
        self.assert_rejected(self.convert(data, "--group", "db", "--host", "::1", "--account", "ops"))

    @unittest.skipUnless(HAS_YAML, "optional PyYAML")
    def test_nested_yaml_and_sibling_memberships(self):
        inventory = """all:
  vars: {ansible_user: ops, note: sensitive-example}
  children:
    prod:
      vars: {ansible_port: 2202}
      children:
        web:
          hosts: {edge: {ansible_host: node.example}}
    other:
      hosts: {absent.example: null, edge: null}
"""
        result = self.convert(inventory, "--group", "web", suffix=".yml")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            {"id": "edge", "host": "node.example", "port": 2202, "account": "ops"}])

    def test_ini_rejects_dynamic_or_incomplete_scopes_without_partial_output(self):
        for data in (
            "[web]\nedge\nnode[01:02]\n",
            "[web]\nedge\n[web:children]\nprod\n[prod:children]\nweb\n",
            "[web]\nedge\n[web:children]\nuptown\n",
            "[web]\nedge ansible_host={{sensitive-example}}\n",
            "[web]\nedge ansible_ssh_common_args='-J sensitive-example'\n",
            "[web]\nedge ansible_connection=local\n",
            "[web]\nedge ansible_port=70000\n",
            "[web]\nedge ansible_port=2022 ansible_port=2023\n",
            "[web]\nedge ansible_host=192.0.2.2\nsame ansible_host=192.0.2.2\n",
            "[web]\nedge\n[other]\nedge\n[web:vars]\nansible_port=2201\n"
            "[other:vars]\nansible_port=2202\n",
        ):
            with self.subTest(data=data):
                self.assert_rejected(self.convert(data, "--account", "ops"))
        self.assert_rejected(self.convert("[web]\nedge\n", "--account", "ops", "--group", "typo"))
        self.assert_rejected(self.convert("[web]\nedge\n"))
        self.assert_rejected(self.convert("[web]\nedge\n", "--account", "ops", adjacent_vars=True))

    @unittest.skipUnless(HAS_YAML, "optional PyYAML")
    def test_yaml_rejects_duplicates_aliases_tags_and_plugin_configuration(self):
        for data in (
            "all: {hosts: {edge: null, edge: null}}",
            "all: &recurse {children: {loop: *recurse}}",
            "all: {hosts: {edge: {ansible_host: !unknown sensitive-example}}}",
            "plugin: service.sensitive-example",
            "all: {hosts: {edge: {ansible_host: '{{sensitive-example}}'}}}",
        ):
            with self.subTest(data=data):
                self.assert_rejected(self.convert(data, "--account", "ops", suffix=".yaml"))


if __name__ == "__main__":
    unittest.main()
