import shutil
import sys
import subprocess
import hashlib
import json
from pathlib import Path

from local.config import HOSTNAME, TOKEN_NAME, SSH_KEY_PATH


def sporestack(*args, capture=False):
    """Run the sporestack CLI with input args and return the finished process."""
    executable = (shutil.which("sporestack")
           or shutil.which("sporestack", path=str(Path(sys.executable).parent)))
    if executable is None:
        sys.exit("The sporestack CLI is missing. Install it: pipx install 'sporestack[cli]'")
    return subprocess.run([executable, *args], text=True, capture_output=capture)


def lookup():
    """Return server info on server called HOSTNAME as a dict, or None if there is none."""
    result = sporestack("server", "json", "--hostname", HOSTNAME, "--token", TOKEN_NAME, capture=True)
    if result.returncode == 0:
        return json.loads(result.stdout)
    if "Could not find any servers" in result.stderr:
        return None
    sys.exit(result.stderr.strip())


def server():
    """Return server info on live server called HOSTNAME, or exit with the reason there is none."""
    server_info = lookup()
    if server_info is None:
        sys.exit(f"No server called {HOSTNAME}: run `python commands.py launch` first.")
    if server_info["deleted_at"]:
        sys.exit(f"{HOSTNAME} was deleted (by {server_info['deleted_by']}). Launch a new one if needed.")
    if server_info["ipv4"] in ("", "0.0.0.0"):
        sys.exit(f"{HOSTNAME} has no IP address yet: try again in a minute.")
    return server_info


def ssh_options(live_server_info):
    return [
        "-i", str(SSH_KEY_PATH),
        "-o", "IdentitiesOnly=yes", # Try only this local key.
        "-o", "StrictHostKeyChecking=accept-new",  # trust a new server on first contact, then check
        "-o", f"HostKeyAlias=sporestack-{live_server_info['machine_id']}",  # remember it by machine, not by IP
        "-o", "ConnectTimeout=15",
    ]


def ssh(live_server_info, command, capture=False, check=True, input=None):
    """Run a shell command on the server. Returns its output if capture=True."""
    result = subprocess.run(["ssh", *ssh_options(live_server_info), f"root@{live_server_info['ipv4']}", command],
                            input=input, text=True, capture_output=capture, check=check)
    return result.stdout


def scp(live_server_info, *args):
    subprocess.run(["scp", *ssh_options(live_server_info), *args], check=True)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()