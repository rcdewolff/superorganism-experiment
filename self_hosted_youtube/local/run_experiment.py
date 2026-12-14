"""Runs on the LAPTOP. Streams the video repeatedly and appends results to runs.csv.

Paced like a real player (0 viewers = idle baseline):
    python stream.py http://SERVER_IP/video --viewers 0 1 5 10 20 --repeats 5

As fast as the network allows:
    python stream.py http://SERVER_IP/video --viewers 1 --repeats 5 --fast
"""
import argparse
import csv
import os
import random
import threading
import time
import uuid
from urllib.parse import urljoin

import requests

CHUNK_SECONDS = 2    # fetch the video in pieces of 2 seconds
BUFFER_SECONDS = 10  # stay at most 10 seconds ahead of playback

FIELDS = ["run", "start", "end", "mode", "viewers", "bytes", "startup_s", "stall_s", "errors"]


def watch(url, size, bitrate, end, stats):
    """1 viewer watching normal speed."""
    session = requests.Session()
    chunk = int(bitrate * 1e6 / 8 * CHUNK_SECONDS)
    position = 0
    began = time.monotonic()
    runs_dry_at = None

    while time.monotonic() < end:
        last = min(position + chunk, size) - 1
        try:
            response = session.get(url, headers={"Range": f"bytes={position}-{last}"}, timeout=10)
            response.raise_for_status()
        except requests.RequestException:
            stats["errors"] += 1
            time.sleep(1)
            continue

        now = time.monotonic()
        if runs_dry_at is None:
            stats["startup_s"] = now - began
            runs_dry_at = now
        elif now > runs_dry_at:
            stats["stall_s"] += now - runs_dry_at
            runs_dry_at = now

        stats["bytes"] += len(response.content)
        runs_dry_at += len(response.content) * 8 / (bitrate * 1e6)
        position = (last + 1) % size

        ahead = runs_dry_at - now
        if ahead > BUFFER_SECONDS:
            time.sleep(max(0, min(ahead - BUFFER_SECONDS, end - now)))


def download(url, end, stats):
    """1 client downloads at full speed."""
    while time.monotonic() < end:
        try:
            with requests.get(url, stream=True, timeout=10) as response:
                response.raise_for_status()
                for piece in response.iter_content(256 * 1024):
                    stats["bytes"] += len(piece)
                    if time.monotonic() >= end:
                        break
        except requests.RequestException:
            stats["errors"] += 1
            time.sleep(1)


def mark(url, run_id, event):
    """Mark start or end of run, will be stored by server in marks.csv."""
    response = requests.get(urljoin(url, "/mark"), params={"run": run_id, "event": event}, timeout=10)
    response.raise_for_status()


def run(args, size, viewers):
    """Perform 1 run of experiment."""
    all_stats = [dict(bytes=0, startup_s=None, stall_s=0, errors=0) for _ in range(viewers)]
    run_id = uuid.uuid4().hex[:8]
    mark(args.url, run_id, "start")
    start, end = time.time(), time.monotonic() + args.seconds
    threads = []
    for stats in all_stats:
        if args.fast:
            thread = threading.Thread(target=download, args=(args.url, end, stats))
        else:
            thread = threading.Thread(target=watch, args=(args.url, size, args.bitrate, end, stats))
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join()
    time.sleep(max(0, end - time.monotonic()))  # only matters for 0 viewers
    mark(args.url, run_id, "end")

    startups = [stats["startup_s"] for stats in all_stats if stats["startup_s"] is not None]
    return {
        "run": run_id,
        "start": round(start, 3),
        "end": round(time.time(), 3),
        "mode": "idle" if viewers == 0 else "fast" if args.fast else "paced",
        "viewers": viewers,
        "bytes": sum(stats["bytes"] for stats in all_stats),
        "startup_s": round(sum(startups) / len(startups), 3) if startups else "",
        "stall_s": round(sum(stats["stall_s"] for stats in all_stats), 2),
        "errors": sum(s["errors"] for s in all_stats),
    }


parser = argparse.ArgumentParser()
parser.add_argument("url")
parser.add_argument("--viewers", type=int, nargs="+", default=[0, 1, 5, 10, 20])
parser.add_argument("--repeats", type=int, default=5)
parser.add_argument("--seconds", type=int, default=60, help="length of one run")
parser.add_argument("--bitrate", type=float, default=2.0, help="of your video, in Mbit/s")
parser.add_argument("--fast", action="store_true", help="download at full speed")
args = parser.parse_args()

head = requests.head(args.url, timeout=10)
head.raise_for_status()
size = int(head.headers["Content-Length"])

plan = args.viewers * args.repeats
random.shuffle(plan)

new_file = not os.path.exists("runs.csv")
with open("runs.csv", "a", newline="") as file:
    out = csv.DictWriter(file, FIELDS)
    if new_file:
        out.writeheader()
    for i, viewers in enumerate(plan, 1):
        result = run(args, size, viewers)
        out.writerow(result)
        file.flush()
        print(f"run {i}/{len(plan)}:", result)
        time.sleep(5)  # let the server settle