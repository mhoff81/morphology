#!/usr/bin/env python3
"""Run a materializer and sample root + descendant process-tree RSS."""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path


def proc_status(pid: int) -> dict:
    values = {}
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith(("VmHWM:", "VmRSS:", "Name:")):
                key, rest = line.split(":", 1)
                if key == "Name":
                    values[key] = rest.strip()
                else:
                    values[key] = int(rest.strip().split()[0]) * 1024
        for line in Path(f"/proc/{pid}/stat").read_text().split():
            pass
    except (FileNotFoundError, ProcessLookupError, IndexError):
        pass
    return values


def parent_of(pid: int) -> int | None:
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().split()
        return int(fields[3])
    except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
        return None


def descendants(root: int) -> dict[int, dict]:
    processes = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        status = proc_status(pid)
        if status:
            processes[pid] = status
    selected = {root}
    changed = True
    while changed:
        changed = False
        for pid in list(processes):
            parent = parent_of(pid)
            if parent in selected and pid not in selected:
                selected.add(pid)
                changed = True
    return {pid: processes[pid] for pid in selected if pid in processes}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--stdout", required=True)
    parser.add_argument("--stderr", required=True)
    parser.add_argument("--env-file", default="/home/projects/erlking_mvp/.env")
    parser.add_argument("--sample-seconds", type=float, default=0.1)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    env = dict(os.environ)
    envfile = Path(args.env_file)
    if envfile.is_file():
        for line in envfile.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    import subprocess
    started = time.time()
    with open(args.stdout, "wb") as out, open(args.stderr, "wb") as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, env=env)
        root_peak = 0
        tree_peak = 0
        child_peak = {}
        samples = 0
        while True:
            try:
                state = Path(f"/proc/{process.pid}/stat").read_text().split()[2]
            except (FileNotFoundError, ProcessLookupError, IndexError):
                break
            if state == "Z":
                break
            tree = descendants(process.pid)
            if not tree:
                break
            samples += 1
            root_peak = max(root_peak, tree.get(process.pid, {}).get("VmRSS", 0))
            total = sum(item.get("VmRSS", 0) for item in tree.values())
            tree_peak = max(tree_peak, total)
            for pid, item in tree.items():
                if pid == process.pid:
                    continue
                key = item.get("Name", "child")
                child_peak[key] = max(child_peak.get(key, 0),
                                      item.get("VmRSS", 0))
            time.sleep(args.sample_seconds)
        pid, status, usage = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
    payload = {
        "command": command,
        "returncode": process.returncode,
        "wall_seconds": round(time.time() - started, 3),
        "samples": samples,
        "peak_root_rss_bytes": root_peak,
        "peak_process_tree_rss_bytes": tree_peak,
        "peak_child_rss_bytes": child_peak,
        "rusage": {
            "maxrss_bytes": usage.ru_maxrss * 1024,
            "user_seconds": round(usage.ru_utime, 3),
            "system_seconds": round(usage.ru_stime, 3),
        },
    }
    Path(args.output).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if process.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
