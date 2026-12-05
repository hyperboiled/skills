"""Summarize one operator-bound, local OpenSSH client diagnostic trace for report.py."""
import argparse
import base64
import binascii
import ipaddress
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Import the adjacent renderer without creating a cache inside the installed skill.
sys.dont_write_bytecode = True
from report import CLASSICAL_KEX, PQ_KEX, endpoint, target_key


HOST_TYPES = {
    "ssh-ed25519": "ED25519", "ssh-rsa": "RSA", "ssh-dss": "DSA",
    "rsa-sha2-256": "RSA", "rsa-sha2-512": "RSA",
    "sk-ssh-ed25519@openssh.com": "ED25519-SK",
    "sk-ecdsa-sha2-nistp256@openssh.com": "ECDSA-SK",
    "ssh-mldsa44-ed25519": "MLDSA44-ED25519",
    "ssh-mldsa44-ed25519@openssh.com": "MLDSA44-ED25519",
    **{f"ecdsa-sha2-nistp{bits}": "ECDSA" for bits in (256, 384, 521)},
}
KEX = PQ_KEX | CLASSICAL_KEX
ALGORITHM = r"[A-Za-z0-9@._+-]{1,120}"
FINGERPRINT = r"(?:SHA256:[A-Za-z0-9+/]{43}|MD5:(?:[0-9a-f]{2}:){15}[0-9a-f]{2})"


class EvidenceError(ValueError):
    """Fixed diagnostic that contains no material from the input files."""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def read_local(path):
    # A FIFO or device is not a saved export.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Supply a regular local file")
        return stream.read()


def trace_session(raw, host, port, account, pinned):
    lines = raw.decode("utf-8", errors="replace").split("\n")
    lines = [line.removesuffix("\r") for line in lines]

    def event(prefix, body):
        hits = [(i, line) for i, line in enumerate(lines) if line.startswith(prefix)]
        require(len(hits) <= 1, "Repeated session marker; supply one handshake without rekeys or multiple hops")
        if not hits:
            return -1, ()
        i, line = hits[0]
        match = re.fullmatch(body, line[len(prefix):])
        require(match, "Unrecognized OpenSSH session marker; review the trace manually")
        return i, match.groups()

    def same_host(value):
        require(endpoint(value) == host, "Observed host conflicts with the selected endpoint")

    def same_port(value):
        require(int(value) == port, "Observed port conflicts with the selected endpoint")

    def address_port(value):
        if value.startswith("["):
            match = re.fullmatch(r"\[([^\]]+)\]:(\d{1,5})", value)
            require(match, "Unsupported host-key lookup identifier")
            same_host(match[1])
            same_port(match[2])
        else:
            same_host(value)
            same_port(22)

    connect_i, connect = event("debug1: Connecting to ", r"(\S+) \[([^\]]+)\] port (\d{1,5})\.")
    login_i, login = event("debug1: Authenticating to ", r"(\S+):(\d{1,5}) as '([^']+)'")
    local_i, _ = event("debug1: Local version string ", r"SSH-2\.0-.*")
    remote_i, _ = event("debug1: Remote protocol version ", r".*")
    kex_i, kex = event("debug1: kex: algorithm: ", f"({ALGORITHM})")
    host_i, host_sig = event("debug1: kex: host key algorithm: ", f"({ALGORITHM})")
    hostkey_i, hostkey = event("debug1: Server host key: ", f"({ALGORITHM}) {FINGERPRINT}")
    pin_i, pin = event("debug1: Host '", r"([^']+)' is known and matches the ([A-Z0-9-]+) host (key|certificate)\.")
    auth_i, auth = event("Authenticated to ", r'(\S+) (?:\(\[([^\]]+)\]:(\d{1,5})\)|\(via proxy\)) using "([\w@.-]+)"\.')

    peer_ips = []
    if connect:
        same_host(connect[0])
        same_port(connect[2])
        peer_ips.append(ipaddress.ip_address(connect[1]))
    if login:
        same_host(login[0])
        same_port(login[1])
        require(login[2] == account, "Observed login conflicts with the selected account")
    if pin:
        address_port(pin[0])
    if auth:
        same_host(auth[0])
        if auth[1] is not None:
            peer_ips.append(ipaddress.ip_address(auth[1]))
            same_port(auth[2])
    if peer_ips:
        try:
            peer_ips.append(ipaddress.ip_address(host))
        except ValueError:
            pass  # The observed address may be the peer for the selected DNS name.
        require(len(set(peer_ips)) == 1, "Conflicting peer addresses in the trace")

    # A previously completed connection plus the beginning of a second is also mixed.
    steps = [max(connect_i, local_i, remote_i, login_i), kex_i, host_i, hostkey_i, pin_i, auth_i]
    steps = [i for i in steps if i >= 0]
    require(steps == sorted(steps), "Out-of-order session markers; review the trace manually")
    if host_sig and hostkey and host_sig[0] in HOST_TYPES:
        expected = "ssh-rsa" if HOST_TYPES[host_sig[0]] == "RSA" else host_sig[0]
        require(hostkey[0] == expected, "Server key conflicts with the negotiated host algorithm")
    if host_sig and pin and host_sig[0] in HOST_TYPES:
        require(HOST_TYPES[host_sig[0]] == pin[1], "Pinned key type conflicts with the negotiated host algorithm")
    conflict = ("differs from the key for the IP address", "Offending key for IP in",
                "REMOTE HOST IDENTIFICATION HAS CHANGED", "POSSIBLE DNS SPOOFING",
                "REVOKED HOST KEY DETECTED")
    if any(signal in line for line in lines for signal in conflict):
        return {"host_trust": "conflict"}
    unsafe_trust = ("Permanently added ", "Host key verification failed",
                    "checking without port identifier")
    if any(signal in line for line in lines for signal in unsafe_trust):
        return {}
    if not (pinned and auth and kex and host_sig and pin and pin[2] == "key"
            and host_sig[0] in HOST_TYPES):
        return {}
    # A known_hosts lookup may be a HostKeyAlias. Require an independent
    # connection port when the completion line only says "via proxy".
    if not (connect or login or auth[2]):
        return {}

    session = {"host_trust": "pinned", "host_signature": host_sig[0]}
    if kex[0] in KEX:
        session["kex"] = kex[0]
    # The completion line identifies the endpoint but omits the login name.
    if not login:
        return session
    session["login_completed"] = True
    if auth[3] != "publickey":
        return session
    session["publickey_authenticated"] = True
    sig_prefix = "debug3: sign_and_send_pubkey: signing using "
    signatures = [i for i, line in enumerate(lines) if line.startswith(sig_prefix)]
    if len(signatures) != 1 or not pin_i < signatures[0] < auth_i:
        return session
    i = signatures[0]
    sig = re.fullmatch(rf"({ALGORITHM}) {FINGERPRINT}", lines[i][len(sig_prefix):])
    # Signing can fail locally or be rejected by the server before a later key succeeds.
    retry = ("Authentications that can continue:", "signing failed", "Offering public key:",
             "Server accepts key:", "Trying private key:", "Next authentication method:",
             "Authenticated using ", "receive packet: type 51")
    if sig and sig[1] in HOST_TYPES and not any(
            marker in line for line in lines[i + 1:auth_i] for marker in retry):
        session["user_signature"] = sig[1]
    return session


# A deliberately limited subset. The key type and encoded key must start after the
# complete options field. A quoted comma or space in a forced command stays inside it.
QUOTED = rb'"(?:\\"|\\(?!")|[^"\\\r\n])*"'
OPTION = rb'[a-zA-Z-]+(?:=' + QUOTED + rb')?'
KEY_LINE = re.compile(rb'(?:(?P<options>' + OPTION + rb'(?:,' + OPTION + rb')*)[ \t]+)?'
                      rb'(?P<key>[a-zA-Z0-9@._+-]+)[ \t]+(?P<blob>[a-zA-Z0-9+/]+=*)(?:[ \t].*)?')
FLAGS = {b"restrict", b"no-agent-forwarding", b"no-port-forwarding", b"no-pty",
         b"no-user-rc", b"no-x11-forwarding", b"no-touch-required", b"verify-required"}


def understood_options(options):
    seen = set()
    for match in re.finditer(OPTION, options or b""):
        option = match[0]
        name, sep, value = option.partition(b"=")
        name = name.lower()
        if name in seen:
            return False
        seen.add(name)
        if not sep and name in FLAGS:
            continue
        if name == b"command" and sep and len(value) > 2:
            continue
        if name == b"from" and sep:
            # General pattern and negation semantics require manual review.
            try:
                for source in value[1:-1].split(b","):
                    ipaddress.ip_network(source.decode("ascii"), strict=False)
                continue
            except ValueError:
                pass
        return False
    return True


def key_type(line):
    entry = KEY_LINE.fullmatch(line)
    if not entry or not understood_options(entry["options"]):
        return None
    kind = entry["key"].decode("ascii")
    if kind not in HOST_TYPES or kind.startswith("rsa-sha2-"):
        return None  # Certificates, external forms and unknown algorithms require review.
    try:
        blob = base64.b64decode(entry["blob"], validate=True)
    except (ValueError, binascii.Error):
        return None
    # Python 3.11 accepts redundant Base64 padding even with validate=True.
    if base64.b64encode(blob) != entry["blob"]:
        return None
    name = entry["key"]
    prefix = len(name).to_bytes(4, "big") + name
    if not blob.startswith(prefix):
        return None
    if kind in ("ssh-mldsa44-ed25519", "ssh-ed25519"):
        # OpenSSH 10.6 encodes exactly one string after the type for these two.
        size = 1344 if kind == "ssh-mldsa44-ed25519" else 32
        body = blob[len(prefix):]
        return kind if len(body) == 4 + size and body[:4] == size.to_bytes(4, "big") else None
    keygen = shutil.which("ssh-keygen", path=os.defpath)
    if not keygen:
        return None
    # Feed only the extracted public record on stdin. Options and comments never
    # reach the program. An older local OpenSSH can decline an unfamiliar format.
    result = subprocess.run([keygen, "-l", "-f", "-"], input=name + b" " + entry["blob"] + b"\n",
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    return kind if result.returncode == 0 else None


def key_file(raw):
    kinds = []
    for line in raw.split(b"\n"):
        line = line.strip(b" \t\r")
        if not line or line.startswith(b"#"):
            continue
        kinds.append(key_type(line))
    return {"path": "Operator-supplied authorized_keys", "types": kinds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("id", "host", "account", "observed-at"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--port", default=22, type=int)
    parser.add_argument("--trace", required=True, type=Path, help="Local diagnostic log of one OpenSSH client session")
    parser.add_argument("--pinned-host", action="store_true", help="Attest that the matching host key was independently enrolled before the session")
    parser.add_argument("--key-file", type=Path, help="Optional authorized_keys export for this account and observation")
    args = parser.parse_args()
    try:
        row = dict(id=args.id, host=args.host, port=args.port, account=args.account)
        _, host, port, account = target_key(row)
        moment = datetime.fromisoformat(args.observed_at.replace("Z", "+00:00"))
        require(moment.utcoffset() == timedelta(0) and moment <= datetime.now(timezone.utc) + timedelta(minutes=5),
                "Supply an observation time in UTC")
        row["observed_at"] = moment.isoformat().replace("+00:00", "Z")
        row["session"] = trace_session(read_local(args.trace), host, port, account, args.pinned_host)
        if args.key_file:
            row["key_files"] = [key_file(read_local(args.key_file))]
        print(json.dumps([row], indent=2))
    except EvidenceError as error:
        parser.exit(2, f"Observation error: {error}\n")
    except (OSError, ValueError, subprocess.SubprocessError):
        parser.exit(2, "Observation error: Invalid metadata or unreadable local evidence\n")



if __name__ == "__main__":
    main()
