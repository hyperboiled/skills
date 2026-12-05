"""Offline regression checks for the operator-supplied OpenSSH trace and key file."""
import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/hyperboiled-ssh-pq-audit/scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import observe
import report


HOST = "pq-lab.example"
ACCOUNT = "lab-operator"
HYBRID = "ssh-mldsa44-ed25519"
# Extract from a successful stdio-only OpenSSH 10.6p2 run, with the local
# account pseudonymized. The fingerprints belong to deleted disposable keys.
TRACE = """debug1: Local version string SSH-2.0-OpenSSH_10.6
debug1: Remote protocol version 2.0, remote software version OpenSSH_10.6
debug1: Authenticating to pq-lab.example:22 as 'lab-operator'
debug1: kex: algorithm: mlkem768x25519-sha256
debug1: kex: host key algorithm: ssh-mldsa44-ed25519
debug1: Server host key: ssh-mldsa44-ed25519 SHA256:ZCFEHFmaBD17OuifJSdIhDw2Bn7DR8q+T4AIFigMnP0
debug1: Host 'pq-lab.example' is known and matches the MLDSA44-ED25519 host key.
debug3: sign_and_send_pubkey: signing using ssh-mldsa44-ed25519 SHA256:D7SYIoRAOv8UBM+kFM9ecGR0KEkGkp2tEjkwXG+97Ds
Authenticated to pq-lab.example (via proxy) using "publickey".
"""
SIGN = next(line for line in TRACE.splitlines() if "signing using" in line)
LOGIN = next(line for line in TRACE.splitlines() if "Authenticating to" in line)
AUTH = next(line for line in TRACE.splitlines() if "Authenticated to" in line)


def parse(trace=TRACE, host=HOST, port=22, account=ACCOUNT, pinned=True):
    return observe.trace_session(trace.encode(), host, port, account, pinned)


def string(value):
    return len(value).to_bytes(4, "big") + value


def public_record(kind, size):
    name = kind.encode()
    # Deterministic structural fixture, with no private key.
    return name + b" " + base64.b64encode(string(name) + string(b"x" * size))


class ObserveTest(unittest.TestCase):
    def test_pinned_authenticated_and_matching_file_through_normal_cli(self):
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work) / "trace"
            keys = Path(work) / "secret-path-never-publish"
            trace.write_text(TRACE, encoding="utf-8")
            blob = public_record(HYBRID, 1344)
            keys.write_bytes(b'command="echo hello, \\"world\\"",from="192.0.2.0/24",restrict '
                             + blob + b" secret-comment-never-publish\n")
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "observe.py"), "--id", "lab",
                 "--host", HOST, "--port", "22", "--account", ACCOUNT,
                 "--observed-at", "2026-12-05T21:08:49Z", "--trace", str(trace),
                 "--pinned-host", "--key-file", str(keys)],
                capture_output=True, check=True, text=True)
        for excluded in ("secret-", "echo hello", str(work), blob.decode().split()[1], "SHA256:"):
            self.assertNotIn(excluded, result.stdout + result.stderr)
        observations = json.loads(result.stdout)
        self.assertEqual(len(observations), 1)
        states = [state for state, _ in report.evaluate(observations[0])[1]]
        self.assertEqual(states, ["Passed"] * 4)

    def test_operator_attestation_pin_line_and_completed_connection_are_required(self):
        self.assertEqual(parse(pinned=False), {})
        self.assertEqual(parse(TRACE.replace(AUTH, "")), {})
        self.assertEqual(parse(TRACE.split("debug1: Host '")[0]), {})
        self.assertEqual(parse("Warning: Permanently added 'pq-lab.example' to known hosts.\n" + TRACE), {})
        no_pin = "\n".join(line for line in TRACE.splitlines() if "is known and matches" not in line)
        self.assertEqual(parse(no_pin), {})

    def test_ip_key_conflict_overrides_matching_name_and_completed_login(self):
        for warning in ("Warning: the MLDSA44-ED25519 host key for 'pq-lab.example' "
                        "differs from the key for the IP address '192.0.2.5'",
                        "Offending key for IP in known_hosts:2"):
            with self.subTest(warning=warning):
                session = parse(TRACE.replace(SIGN, warning + "\n" + SIGN))
                self.assertEqual(session, {"host_trust": "conflict"})

    def test_completed_password_login_is_bound_to_matching_account(self):
        trace = TRACE.replace(SIGN, "").replace('using "publickey".', 'using "password".')
        self.assertIs(parse(trace).get("login_completed"), True)
        self.assertNotIn("publickey_authenticated", parse(trace))
        self.assertNotIn("login_completed", parse(trace.replace(LOGIN, "")))

    def test_redacted_login_line_cannot_identify_authenticated_account(self):
        # A proxy completion omits the port and HostKeyAlias is an arbitrary
        # trust-store name. Even a matching pin cannot establish the route here.
        redacted = TRACE.replace(LOGIN, "")
        self.assertEqual(parse(redacted, account="other-user"), {})
        incomplete = parse(redacted.replace("(via proxy)", "([192.0.2.5]:22)"),
                           account="other-user")
        self.assertEqual(incomplete["kex"], "mlkem768x25519-sha256")
        self.assertNotIn("publickey_authenticated", incomplete)
        self.assertNotIn("user_signature", incomplete)
        with self.assertRaises(ValueError):
            parse(account="other-user")
        with self.assertRaises(ValueError):
            parse(TRACE.replace(LOGIN, ""), port=2201)

    def test_checks_direct_peer_port_host_and_non_default_port_pin(self):
        direct = ("debug1: Connecting to pq-lab.example [192.0.2.5] port 2201.\n" + TRACE
                  .replace("example:22", "example:2201")
                  .replace("Host 'pq-lab.example'", "Host '[pq-lab.example]:2201'")
                  .replace("(via proxy)", "([192.0.2.5]:2201)"))
        self.assertEqual(parse(direct, port=2201)["user_signature"], HYBRID)
        for broken in (direct.replace("([192.0.2.5]", "([192.0.2.6]"),
                       direct.replace("]:2201)", "]:22)"),
                       direct.replace("Connecting to pq-lab.", "Connecting to unrelated."),
                       direct.replace("as 'lab-operator'", "as 'other'"),
                       direct.replace("[pq-lab.example]:2201'", "[pq-lab.example]:22'")):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                parse(broken, port=2201)

    def test_offers_failed_attempts_and_other_auth_methods_never_prove_the_signer(self):
        for replacement in ("debug1: Server accepts key: ED25519 SHA256:example",
                            SIGN + "\ndebug1: Authentications that can continue: publickey",
                            SIGN + "\n" + SIGN, SIGN + "\nsign_and_send_pubkey: signing failed",
                            SIGN + "\ndebug1: Offering public key: another key"):
            self.assertNotIn("user_signature", parse(TRACE.replace(SIGN, replacement)))
        self.assertNotIn("user_signature", parse(TRACE.replace('using "publickey".', 'using "password".')))

    def test_combined_out_of_order_or_mismatched_traces_are_rejected(self):
        for broken in (TRACE + TRACE, TRACE + LOGIN, TRACE + "debug1: kex: algorithm: curve25519-sha256",
                       TRACE.replace("matches the MLDSA44-ED25519", "matches the ED25519"),
                       TRACE.replace("Server host key: ssh-mldsa44-ed25519", "Server host key: ssh-ed25519")):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                parse(broken)

    def test_key_file_parses_only_reliable_entries_without_comments_or_quoted_embedded_keys(self):
        key = public_record(HYBRID, 1344)
        classical = public_record("ssh-ed25519", 32)
        expect_unknown = (b"cert-authority " + key, b"principals=\"ops\" " + key,
                          key.replace(b"ssh-mldsa44-ed25519 ", b"ssh-mldsa44-ed25519-cert ", 1),
                          b"unknown-option " + key, b'command="never ends ' + key,
                          key.replace(b"ssh-mldsa44-ed25519 ", b"ssh-ed25519 ", 1),
                          public_record(HYBRID, 1343), key + b"=", b"ssh-ed25519 QUJD",
                          b'command="echo ' + key + b'" invalid record')
        for line in expect_unknown:
            with self.subTest(prefix=line[:24]):
                self.assertEqual(observe.key_file(line)["types"], [None])
        file = b"\n".join((b"# ignore\xff", key, b"restrict " + key, b"no-pty " + classical, b"bogus"))
        self.assertEqual(observe.key_file(file)["types"], [HYBRID, HYBRID, "ssh-ed25519", None])
        self.assertEqual(observe.key_file(b"# only\n")["types"], [])


if __name__ == "__main__":
    unittest.main()
