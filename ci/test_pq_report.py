"""Exercise the offline report CLI with synthetic observations. No SSH or Ansible required."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'skills/hyperboiled-ssh-pq-audit/scripts/report.py'
TARGET = dict(id='edge', host='192.0.2.21', port=2222, account='ops')
HYBRID = 'ssh-mldsa44-ed25519'


def observation():
    return dict(TARGET, observed_at='2024-01-03T11:00:00Z', session={
        'kex': 'mlkem768x25519-sha256', 'host_signature': HYBRID, 'host_trust': 'pinned',
        'publickey_authenticated': True, 'user_signature': HYBRID,
    }, key_files=[{'path': '.ssh/authorized_keys', 'types': [HYBRID]}])


def ansible():
    # The empty built-in ungrouped group is omitted by ansible-inventory --list.
    return {'_meta': {'hostvars': {'edge': {'ansible_host': '192.0.2.21', 'ansible_port': 2222,
                                           'ansible_user': 'ops'}}},
            'all': {'children': ['ungrouped', 'lab']}, 'lab': {'hosts': ['edge']}}


class ReportTest(unittest.TestCase):
    def run_report(self, inventory, evidence=None, flags=(), extension='.json'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inv = root / ('inventory' + extension)
            inv.write_text(inventory if isinstance(inventory, str) else json.dumps(inventory), encoding='utf-8')
            target = root / 'report.html'
            args = [sys.executable, '-B', str(SCRIPT), '--inventory', str(inv), '--html', str(target), *flags]
            if evidence is not None:
                obs = root / 'evidence.json'
                obs.write_text(evidence if isinstance(evidence, str) else json.dumps(evidence), encoding='utf-8')
                args.extend(['--evidence', str(obs)])
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            page = target.read_text(encoding='utf-8') if target.exists() else ''
            return result, page

    def assert_rejected(self, *args, **kwargs):
        result, page = self.run_report(*args, **kwargs)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertFalse(page)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('\x1b', result.stderr)

    def test_materialized_ansible_scope_and_missing_observation(self):
        inventory = ansible()
        inventory['lab']['hosts'].append('worker')  # No hostvars for an ordinary DNS alias.
        result, page = self.run_report(inventory, [observation()], flags=['--account', 'ops'])
        self.assertEqual(result.returncode, 0, result.stderr)
        for output in (result.stdout, page):
            self.assertIn('4 passed · 0 review · 4 unknown', output)
            self.assertIn('ops@worker:22', output)
            self.assertIn('2 target/account pairs', output)

    def test_unflattened_port_dangling_group_and_cycle_cannot_disappear(self):
        group_vars = ansible()
        del group_vars['_meta']['hostvars']['edge']['ansible_port']
        group_vars['lab']['vars'] = {'ansible_port': 2205}
        wrong_observation = dict(observation(), port=22)
        self.assert_rejected(group_vars, [wrong_observation])
        for child in ('missing', 'all'):
            inventory = ansible()
            inventory['lab']['children'] = [child]
            self.assert_rejected(inventory, [observation()])

    def test_legacy_connection_names_match_only_when_unambiguous(self):
        inventory = ansible()
        entry = inventory['_meta']['hostvars']['edge']
        entry.clear()
        entry.update(ansible_ssh_host='192.0.2.21', ansible_ssh_port='2222', ansible_ssh_user='ops')
        result, _ = self.run_report(inventory, [observation()])
        self.assertEqual(result.returncode, 0, result.stderr)
        entry['ansible_port'] = 2222
        result, _ = self.run_report(inventory, [observation()])
        self.assertEqual(result.returncode, 0, result.stderr)
        entry['ansible_ssh_port'] = 2200
        self.assert_rejected(inventory, [observation()])

    def test_paramiko_overrides_cannot_match_evidence_for_the_default_endpoint(self):
        for option, override in (("host", "other.example"), ("port", 2203), ("user", "deploy")):
            inventory = ansible()
            entry = inventory["_meta"]["hostvars"]["edge"]
            entry.update(ansible_connection="paramiko_ssh")
            entry["ansible_paramiko_" + option] = override
            self.assert_rejected(inventory, [observation()])

    def test_duplicate_json_and_ambiguous_evidence_are_rejected(self):
        payload = json.dumps([observation()]).replace('"publickey_authenticated": true',
                           '"publickey_authenticated": false, "publickey_authenticated": true')
        self.assert_rejected([TARGET], payload)
        for key in ('port', 'account'):
            row = dict(TARGET, port=22)
            obs = dict(observation(), port=22)
            del obs[key]
            self.assert_rejected([row], [obs])
        obs = observation()
        obs['session']['supported_kex'] = ['mlkem768x25519-sha256']
        self.assert_rejected([TARGET], [obs])

    def test_invalid_key_types_and_hidden_invalid_algorithm_are_rejected(self):
        for value in ({}, [], 0):
            obs = observation()
            obs['key_files'][0]['types'] = [value]
            self.assert_rejected([TARGET], [obs])
        obs = observation()
        obs['session'].update(host_trust='unknown', user_signature=42)
        self.assert_rejected([TARGET], [obs])

    def test_unrecognized_entries_keep_reviewed_files_from_passing(self):
        obs = observation()
        obs['key_files'] = [{'path': 'Operator-supplied authorized_keys', 'types': [HYBRID, None]}]
        result, page = self.run_report([TARGET], [obs])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('3 passed · 0 review · 1 unknown', result.stdout)
        self.assertIn('unclassified', page.lower())

    def test_experimental_classical_unrecognized_and_unverified_stay_separate(self):
        obs = observation()
        obs['session'].update(kex='curve25519-no-such-kex', host_signature='ssh-mldsa44-ed25519@openssh.com',
                              user_signature='ssh-ed25519')
        result, _ = self.run_report([TARGET], [obs])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 passed · 2 review · 1 unknown', result.stdout)
        self.assertIn('needs classification', result.stdout)
        obs['session'] = {'host_trust': 'unknown', 'kex': 'mlkem768x25519-sha256'}
        result, _ = self.run_report([TARGET], [obs])
        self.assertIn('1 passed · 0 review · 3 unknown', result.stdout)

    def test_partial_scope_banner_precedes_healthy_subset_in_text_and_html(self):
        for flags, fragment in ((['--unresolved-count', '2'], '2 unresolved'),
                                (['--partial-inventory'], 'unknown')):
            with self.subTest(flags=flags):
                result, page = self.run_report([TARGET], [observation()], flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                for output in (result.stdout, page):
                    self.assertLess(output.index('INCOMPLETE INVENTORY'), output.index('4 passed'))
                    self.assertIn(fragment, output.lower())
                    self.assertIn('1 target/account pair', output)
                    self.assertNotIn('pair(s)', output)

    def test_empty_resolved_inventory_requires_explicit_incomplete_scope(self):
        self.assert_rejected([])
        self.assert_rejected([], flags=['--unresolved-count', '-1'])
        result, page = self.run_report([], flags=['--unresolved-count', '3'])
        self.assertEqual(result.returncode, 0, result.stderr)
        for output in (result.stdout, page):
            self.assertIn('INCOMPLETE INVENTORY', output)
            self.assertIn('3 unresolved', output)
            self.assertIn('0 target/account pairs', output)

    def test_ipv6_text_port_and_untrusted_inputs(self):
        result, page = self.run_report('[2001:db8::22]:2202\n', flags=['--account', 'ops'], extension='.txt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('ops@[2001:db8::22]:2202', page)
        for endpoint in ('-F.example', '[bad\x1bhost]:2202', 'server.example..', '[2001:db8::1%bad scope]'):
            self.assert_rejected(endpoint, flags=['--account', 'ops'], extension='.txt')
        self.assert_rejected([dict(TARGET, id='$(printf danger)')])
        self.assert_rejected([dict(TARGET, account='-oProxyCommand')])
        obs = observation()
        obs['key_files'][0]['path'] = 'authorized_keys<test>&.bak'
        result, page = self.run_report([TARGET], [obs])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('authorized_keys&lt;test&gt;&amp;.bak', page)
        self.assertNotIn('authorized_keys<test>', page)

    def test_unbracketed_ipv6_keeps_its_literal_address_and_standard_port(self):
        result, page = self.run_report('::1\n', flags=['--account', 'ops'], extension='.txt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('ops@[::1]:22', page)

    def test_source_and_client_context_are_visible_and_escaped(self):
        obs = dict(observation(), source='Local lab <A>', client_context='OpenSSH 10.6p2 & test user')
        result, page = self.run_report([TARGET], [obs])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(obs['source'], result.stdout)
        self.assertIn(obs['client_context'], result.stdout)
        self.assertIn('Local lab &lt;A&gt;', page)
        self.assertIn('OpenSSH 10.6p2 &amp; test user', page)
        self.assertNotIn('<A>', page)

    def test_shared_endpoint_and_observation_cannot_create_extra_passing_rows(self):
        self.assert_rejected([TARGET, dict(TARGET, id='another-alias')], [observation()])
        self.assert_rejected([TARGET], [dict(observation(), port=22)])
        self.assert_rejected([TARGET], [observation(), observation()])

    def test_ca_verified_session_does_not_certify_the_ca_signature(self):
        obs = observation()
        obs['session']['host_trust'] = 'ca-verified'
        result, _ = self.run_report([TARGET], [obs])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('3 passed · 0 review · 1 unknown', result.stdout)
        self.assertIn('CA signatures', result.stdout)

    def test_session_and_classification_coverage_exclude_missing_evidence(self):
        targets = [dict(TARGET, id=name, host=name + '.example') for name in
                   ('publickey', 'password', 'file', 'conflict', 'missing')]
        evidence = [dict(observation(), **target) for target in targets[:4]]
        evidence[1]['session'] = dict(host_trust='pinned', login_completed=True,
                                      kex='curve25519-sha256')
        evidence[2].pop('session')
        evidence[3]['session']['host_trust'] = 'conflict'
        result, page = self.run_report(targets, evidence)
        self.assertEqual(result.returncode, 0, result.stderr)
        for output in (result.stdout, page):
            self.assertIn('2 verified sessions', output)
            self.assertIn('KEX 2/5', output)
            self.assertIn('Host signature 1/5', output)
            self.assertIn('User signature 1/5', output)
            self.assertIn('Reviewed key files 4/5', output)
            self.assertIn('Conflicting host identity evidence', output)

    def test_login_completion_is_a_boolean_and_consistent_with_publickey_login(self):
        for value in (False, 'true', 1):
            obs = observation()
            obs['session']['login_completed'] = value
            self.assert_rejected([TARGET], [obs])


if __name__ == '__main__':
    unittest.main()
