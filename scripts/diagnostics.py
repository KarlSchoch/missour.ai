#!/usr/bin/python3 -I
"""Restricted login shell for independent agent accounts."""
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = {"PATH": "/usr/bin:/bin", "HOME": str(ROOT), "LANG": "C.UTF-8"}


def check_youtube(video_id):
    # One extraction at a time. Never return signed URLs or upstream errors.
    with (ROOT / "probe.lock").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "Probe already running."
        result = subprocess.run(
            [ROOT / "venv/bin/python", "-Es", ROOT / "youtube_worker.py",
             "metadata", f"https://www.youtube.com/watch?v={video_id}",
             "--socket-timeout", "10"],
            env=ENV, cwd=ROOT, timeout=45, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        if result.returncode:
            detail = result.stderr.lower()
            if b"bot" in detail or b"sign in" in detail:
                return "YouTube requested sign-in or a bot check."
            if b"429" in detail:
                return "YouTube rate limited the request."
            return "Metadata unavailable or video ineligible."
    return None


def main():
    if sys.argv[1:] != ["-c", "diagnostics"]:
        return "Restricted account."
    command = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    role = Path("/etc/missourai-agent-role").read_text().strip()
    if role == "development" and ROOT.name == "missourai-dev":
        if re.fullmatch(r"test (django|frontend|billing|ui)", command):
            os.execve("/usr/bin/sudo", ["sudo", "-n", str(ROOT / "host"), *command.split()], ENV)
        return "Development requires a test suite."
    if role != "production" or ROOT.name != "missourai-diag":
        return "Wrong host role."
    if command == "status":
        for program in (["/usr/bin/uptime"], ["/usr/bin/df", "-h", "/"],
                        ["/usr/bin/systemctl", "is-active", "docker", "netdata"]):
            subprocess.run(program, env=ENV, timeout=5, stdin=subprocess.DEVNULL, check=True)
        return None
    match = re.fullmatch(r"youtube ([A-Za-z0-9_-]{11})", command)
    if match:
        error = check_youtube(match[1])
        if not error:
            print("YouTube metadata retrieved and validated.")
        return error
    return "Allowed commands: status | youtube VIDEO_ID"


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.TimeoutExpired:
        sys.exit("Diagnostic timed out.")
    except (OSError, subprocess.CalledProcessError):
        sys.exit("Diagnostic failed. Check service state and installation.")
