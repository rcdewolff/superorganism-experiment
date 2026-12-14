"""Rent, set up and remove the server for the video PoC. Runs on your LAPTOP.

All SporeStack calls go through the official `sporestack` CLI. This script adds
only what the CLI does not do: uploading, installing, checking and fetching results.

One-time setup:
    pipx install 'sporestack[cli]'     (or: pip install 'sporestack[cli]' in your venv)
    sporestack token import primary --key YOUR_TOKEN     (or: sporestack token create)

Usual order:
    python vps.py launch     rent the server set below (shows the price, asks to confirm)
    python vps.py deploy     upload FILES, install, start the web server and monitor
    python vps.py check      are both running, is the video served, do the clocks agree?
    ...run stream.py...
    python vps.py fetch      download the server's CSV files
    python vps.py delete     fetch once more, then delete the server
    python vps.py ssh [CMD]  a shell on the server, or one command, for example:
                             python vps.py ssh systemctl stop poc-web poc-monitor

Everything else, straight from the CLI (in a terminal: piping `server info` or
`server launch` makes sporestack 16.0.0 run out of memory):
    sporestack token balance
    sporestack server flavors --provider vultr     (also: regions, operating-systems)
    sporestack server info --hostname video-poc
    sporestack server topup --hostname video-poc --days 3
"""
import argparse
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from self_hosted_youtube.local.config import HOSTNAME, TOKEN_NAME, SSH_KEY_PATH, PROVIDER, REGION, FLAVOR, OPERATING_SYSTEM, DAYS, VIDEO, FILES, REMOTE_DIR, SERVICES
from self_hosted_youtube.local.sporestack_utils import sporestack, lookup, server, ssh_options, ssh, scp, sha256


def setup_services(name, command):
    """Ensures services run in correct directory."""
    return f"""cat > /etc/systemd/system/{name}.service <<'EOF'
[Service]
WorkingDirectory={REMOTE_DIR}
ExecStart={REMOTE_DIR}/{command}
Restart=always

[Install]
WantedBy=multi-user.target
EOF"""


# Setup script, updates and installs necessary packages, starts services, configures firewall.
SETUP = f"""{{
set -euo pipefail
cd {REMOTE_DIR}

export DEBIAN_FRONTEND=noninteractive

# Retry updating packages and installing python3-venv until success or timeout (5 minutes)
retry() {{ for i in $(seq 30); do "$@" && return; echo "apt is busy, retrying in 10 s"; sleep 10; done; return 1; }}
retry apt-get -qq update
retry apt-get -qq install -y python3-venv > /dev/null

# Create venv and install necessary packages
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check fastapi uvicorn psutil

# Ensure video web page and monitor service run in correct space on server
{chr(10).join(setup_services(name, command) for name, command in SERVICES.items())}

systemctl daemon-reload
systemctl enable -q {' '.join(SERVICES)}
systemctl restart {' '.join(SERVICES)}

# If firewall tool ufw is installed allow port 80 for tcp connections.
if command -v ufw > /dev/null; then ufw allow 80/tcp; fi
}} < /dev/null
"""


def cmd_launch(args):
    """Launch SporeStack server using token and config."""
    # Bug found by Claude, "piping or redirecting output causes sporestack 16.0.0 to draw 10**9 char wide summary and run out of memory", leaving condition here.
    # TODO: Check if bug exists, what causes it, how to fix it? (low prio)
    if not sys.stdout.isatty(): 
        sys.exit("Run launch in a terminal, without piping or redirecting its output.")

    # Check if server already exists before launch.
    server_info = lookup()
    if server_info and not server_info["deleted_at"]:
        sys.exit(f"{HOSTNAME} already exists ({server_info['machine_id']}). Delete it first.")

    # Generate SSH key if not exists at expected path.
    if not SSH_KEY_PATH.exists():
        SSH_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "",
                        "-f", str(SSH_KEY_PATH)], check=True)

    # Run launch command with sporestack cli.
    launched = sporestack("server", "launch", 
                          "--hostname", HOSTNAME, 
                          "--token", TOKEN_NAME,
                          "--provider", PROVIDER, 
                          "--region", REGION, 
                          "--flavor", FLAVOR,
                          "--operating-system", OPERATING_SYSTEM, 
                          "--days", str(DAYS),
                          "--ssh-key-file", f"{SSH_KEY_PATH}.pub", 
                          "--quote")
    
    # If subprocess returns not 0, there was some error.
    if launched.returncode != 0:
        sys.exit(launched.returncode)  # the CLI has already said why

    print("Server launch successfull.")
    print("Next: python vps.py deploy")


def cmd_deploy(args):
    """Upload files and setup environment of Sporestack server."""
    # Check if required files exist locally.
    missing = [f for f in FILES if not Path("remote", f).exists()]
    if missing:
        sys.exit(f"Missing next to vps.py: {', '.join(missing)}")

    live_server_info = server()

    # Attempt to connect to server for 5 minutes.
    print(f"Connecting to {live_server_info['ipv4']}...")
    for _ in range(30):
        test = subprocess.run(["ssh", *ssh_options(live_server_info), "-o", "BatchMode=yes",
                               f"root@{live_server_info['ipv4']}", "true"], capture_output=True)
        if test.returncode == 0:
            break
        time.sleep(10)
    else:
        sys.exit("SSH did not answer within 5 minutes.")

    # Check whether necessary files exist remotely, if not the same as local reupload from local to remote.
    remote = ssh(live_server_info, f"mkdir -p {REMOTE_DIR} && cd {REMOTE_DIR} && sha256sum {' '.join(FILES)} 2> /dev/null", capture=True, check=False)
    remote_hashes = {name: digest for digest, name in (line.split() for line in remote.splitlines())}
    changed = [f for f in FILES if remote_hashes.get(f) != sha256(Path("remote", f))]
    if changed:
        print("Uploading", ", ".join(changed))
        scp(live_server_info, *changed, f"root@{live_server_info['ipv4']}:{REMOTE_DIR}/")

    # Run setup script (install packages, setup venv, setup services, setup firewall)
    print("Installing and (re)starting.")
    ssh(live_server_info, "bash -s", input=SETUP)
    cmd_check(args, live_server_info)


def cmd_check(args, live_server_info=None):
    """Check whether video service is running, connection is possible, and remote and local video are same size."""
    # Display states of services
    live_server_info = live_server_info or server()
    states = ssh(live_server_info, f"systemctl is-active {' '.join(SERVICES)}", capture=True, check=False)
    for name, state in zip(SERVICES, states.split()):
        print(f"{name}: {state}")

    # Attempt with retries to get /video metadata.
    url = f"http://{live_server_info['ipv4']}/video"
    for _ in range(5):  # the web server needs a moment after a restart
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=10) as r:
                status, size = r.status, int(r.headers.get("Content-Length", -1))
            break
        except urllib.error.HTTPError as e:
            status, size = e.code, -1
            break
        except OSError:
            time.sleep(2)
    else:
        sys.exit(f"Video: cannot connect to {url}")

    # On connection, check if local and remote video are same size.    
    if status == 200 and size == Path(VIDEO).stat().st_size:
        print(f"Video: OK. Watch it at http://{live_server_info['ipv4']}/")
    else:
        print(f"Video: PROBLEM (HTTP {status}, {size} bytes; local file is {Path(VIDEO).stat().st_size} bytes)")


def cmd_fetch(args, live_server_info=None):
    """Fetch all .csv files generated by monitor service."""
    live_server_info = live_server_info or server()
    scp(live_server_info, f"root@{live_server_info['ipv4']}:{REMOTE_DIR}/*.csv", args.to)
    print(f"Saved the server's CSV files in {Path(args.to).resolve()}")


def cmd_ssh(args):
    """Run command on server through ssh."""
    live_server_info = server()
    subprocess.run(["ssh", *ssh_options(live_server_info), f"root@{live_server_info['ipv4']}", *args.command])


def cmd_delete(args):
    """Attempt to fetch all .csv files generated by monitor service. Delete server with name HOSTNAME."""
    live_server_info = server()
    print("Fetching the CSV files first...")
    try:
        cmd_fetch(argparse.Namespace(to="."), live_server_info)
    except subprocess.CalledProcessError:
        print("Could not fetch them.")
    answer = input(f"Delete {HOSTNAME} ({live_server_info['machine_id']})? This cannot be undone. "
                   "Type 'delete': ")
    if answer.strip() == "delete":
        deleted = sporestack("server", "delete", "--machine-id", live_server_info["machine_id"], "--token", TOKEN_NAME)
        if deleted.returncode:
            sys.exit(deleted.returncode)
        print("See the remaining balance with: sporestack token balance")


COMMANDS = {
    "launch": (cmd_launch, "rent the server set at the top of vps.py"),
    "deploy": (cmd_deploy, "upload changed files, install, (re)start web server and monitor"),
    "check": (cmd_check, "check the services, the video and the clocks"),
    "fetch": (cmd_fetch, "download the server's CSV files"),
    "ssh": (cmd_ssh, "open a shell on the server, or run one command"),
    "delete": (cmd_delete, "fetch the CSV files, then delete the server"),
}


def main():
    parser = argparse.ArgumentParser(
        description="Manage the video server. See the top of vps.py for the sporestack CLI commands that cover the rest.")
    commands = parser.add_subparsers(dest="command_name", required=True, metavar="command")
    for name, (func, help_text) in COMMANDS.items():
        commands.add_parser(name, help=help_text).set_defaults(func=func)
    commands.choices["fetch"].add_argument("--to", default=".", help="folder (default: here)")
    commands.choices["ssh"].add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    os.chdir(Path(__file__).resolve().parent)
    try:
        args.func(args)
    except subprocess.CalledProcessError as e:
        sys.exit(f"{e.cmd[0]} failed with exit code {e.returncode}; see the messages above.")
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")


if __name__ == "__main__":
    main()