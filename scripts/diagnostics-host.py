#!/usr/bin/python3 -I
"""Root-owned entry point. Never unpack, import or build client code on the host."""
import fcntl
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys

HOME = Path("/var/lib/missourai-diag")
DOCKER = "/usr/bin/docker"
SERVICES = ("web", "celery-worker", "nginx")
SUITES = ("django", "frontend", "billing", "ui")
EVENTS = (
    "YouTube processing failed", "Transcription background job failed",
    "Transcription failure cleanup needs recovery", "Duplicate transcription task ignored",
    "transcription_billing_reconciliation_required", "transcription_billing_flag_failed",
    "Internal Server Error", "Bad Request", "Forbidden", "Not Found",
    "upstream timed out", "connect() failed", "upstream prematurely closed connection",
    "disk I/O error", "database is locked", "rate limit", "Sign in to confirm",
    "pricing_resolution_failed", "usage_reconciliation_marking_failed",
    "tagging_call_failed", "transcription_call_failed", "Could not enqueue video job",
    "status=failed",
)


def summarize(line):
    """Reconstruct a small set of fields. Never forward free text or query strings."""
    stamp, _, text = line.partition(" ")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z", stamp):
        return None
    fields = []
    proxy = re.fullmatch(r"diagnostic_status (GET|POST|HEAD|PUT|DELETE|PATCH|OPTIONS) ([45]\d\d) (\d+\.\d+)", text)
    if proxy:
        fields.extend(proxy.groups()[:2])
        fields.append(proxy[3] + "s")
    http = re.search(r'"(GET|POST|HEAD|PUT|DELETE|PATCH|OPTIONS) [^"]* HTTP/[\d.]+" ([45]\d\d)\b', text)
    if http:
        fields.extend(http.groups())
    frame = re.match(r'\s*File "/app/missourai_django/([\w/]+\.py)", line (\d+)', text)
    if frame:
        fields.append(":".join(frame.groups()))
    exception = re.match(r"^(?:[\w.]+\.)?([A-Za-z]\w{0,64}(?:Error|Exception|Failure|Denied|Blocked|Timeout)):", text)
    if exception:
        fields.append(exception[1])
    level = re.search(r"\b(ERROR|WARNING|CRITICAL|WARN|FATAL)\b", text)
    if level:
        fields.append(level[1])
    fields.extend(event for event in EVENTS if event.lower() in text.lower())
    for key, value in re.findall(r"\b(job_id|background_job_id|attempt_id|transcript_id|usage_event_id)=(\d{1,20})\b", text):
        fields.append(f"{key}={value}")
    if fields:
        return stamp[:19] + "Z " + " ".join(fields)


def logs(service):
    project = (HOME / "project").read_text().strip()
    containers = subprocess.check_output([
        DOCKER, "ps", "-q", "--filter", "label=com.docker.compose.project=" + project,
        "--filter", "label=com.docker.compose.service=" + service,
    ], timeout=10, text=True).split()
    if not containers:
        sys.exit("No running service found. Check diagnostics project configuration.")
    for container in containers:
        # Both Docker streams contain application data. Never inherit stderr.
        result = subprocess.run(
            [DOCKER, "logs", "--timestamps", "--since", "24h", "--tail", "500", container],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=True,
        )
        rows = [summarize(line[:4096]) for line in result.stdout.decode(errors="replace").splitlines()]
        print(service, container)
        print("\n".join(filter(None, rows)) or "No matching diagnostic events.")


def test(suite):
    name = "missourai-diag-" + secrets.token_hex(12)
    command = [
        DOCKER, "run", "--rm", "-i", "--pull=never", "--name", name,
        "--user=10001:10001", "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--log-driver=none", "--pids-limit=256",
        "--cpus=1", "--memory=1536m", "--memory-swap=1536m", "--shm-size=256m",
        "--tmpfs=/tmp:rw,nosuid,nodev,size=512m,mode=1777", "--ulimit=core=0",
        "missourai-diag-runner:local", suite,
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
    if action == "logs" and target in SERVICES:
        return logs(target)
    if action == "test" and target in SUITES:
        with open("/run/missourai-diag-test.lock", "w") as lock:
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
