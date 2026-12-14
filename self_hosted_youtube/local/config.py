from pathlib import Path

# Sporestack hostname and keys configuration
HOSTNAME = "video-poc" # Hostname + token is unique server
TOKEN_NAME = "primary"  # Token name in sporestack CLI, `sporestack token import primary --key YOUR_TOKEN_HERE`
SSH_KEY_PATH = Path.home() / ".sporestack" / "sshkey" / TOKEN_NAME / "id_ed25519" # Sporestack cli default ssh key location (ssh key generated on first launch if it doesn't exist yet).

# Sporestack server details
# For more details:
# `sporestack server flavors` `sporestack server operating_systems` `sporestack server regions`
PROVIDER = "digitalocean"
REGION = "ams3"
FLAVOR = "vps-1vcpu-1gb"
OPERATING_SYSTEM = "debian-13"
DAYS = 1

# Scripts and files to run on Sporestack server
VIDEO = "Wildebeest_ The Great Migration & Survival _ African Wildlife Documentary.mp4" # video file name (lives in /self_hosted_youtube/remote/)
FILES = ["serve_video.py", "monitor.py", VIDEO] # all file names (live in /self_hosted_youtube/remote/)
REMOTE_DIR = "/root/poc" # Remote dir to store files in (also where services will run)
SERVICES = {
    "poc-web": ".venv/bin/uvicorn serve_video:app --host 0.0.0.0 --port 80 --no-access-log",
    "poc-monitor": ".venv/bin/python monitor.py",
} # Services to run (from REMOTE_DIR) on server, with commands to run them