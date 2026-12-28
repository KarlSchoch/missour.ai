#!/usr/bin/python3 -I
"""Root-owned entry point. Never unpack, import or build client code on the host."""
import fcntl
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys

HOME = Path("/var/lib/missourai-dev")
DOCKER = "/usr/bin/docker"
SUITES = ("django", "frontend", "billing", "ui")


def test(suite):
    name = "missourai-dev-" + secrets.token_hex(12)
    command = [
        DOCKER, "run", "--rm", "-i", "--pull=never", "--name", name,
        "--user=10001:10001", "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--log-driver=none", "--pids-limit=256",
        "--cpus=1", "--memory=1536m", "--memory-swap=1536m", "--shm-size=256m",
        "--tmpfs=/tmp:rw,nosuid,nodev,size=512m,mode=1777", "--ulimit=core=0",
        "missourai-dev-runner:local", suite,
    ]
    try:
        return subprocess.run(command, timeout=900).returncode
    finally:
        subprocess.run([DOCKER, "rm", "-f", name], timeout=15,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def interrupted(*_):
    raise SystemExit("Interrupted.")


def main():
    os.chdir("/")
    os.environ.clear()
    # Do not inherit a root Docker config with automatic proxy credentials.
    os.environ.update(PATH="/usr/bin:/bin", HOME=str(HOME), DOCKER_CONFIG=str(HOME / ".docker"))
    if len(sys.argv) != 3:
        sys.exit("Invalid request.")
    action, target = sys.argv[1:]
    if Path("/etc/missourai-agent-role").read_text().strip() != "development":
        sys.exit("Wrong host role.")
    if action == "test" and target in SUITES:
        with open("/run/missourai-dev-test.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                sys.exit("Another test is running.")
            signal.signal(signal.SIGHUP, interrupted)
            signal.signal(signal.SIGTERM, interrupted)
            return test(target)
    sys.exit("Invalid request.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.TimeoutExpired:
        sys.exit("Diagnostic timed out.")
    except (OSError, subprocess.CalledProcessError):
        sys.exit("Diagnostic failed. Check Docker and service state.")
