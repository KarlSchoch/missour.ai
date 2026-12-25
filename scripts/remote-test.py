"""Stream a working-tree snapshot to one disposable test container over SSH."""
import argparse
import io
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PATHS = ("frontend", "missourai_django", "test/fixtures", "scripts/billing-test-server.py",
         "scripts/ui-test-server.py", "poetry.lock", "pyproject.toml")
EXCLUDE = {"media", "logs", "node_modules", "dist", "__pycache__", "local_settings.py"}


def snapshot(stream, label):
    names = subprocess.check_output(["git", "ls-files", "-z", "--", *PATHS], cwd=ROOT)
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name in sorted(set(names.decode().split("\0")) - {""}):
            path = ROOT / name
            parts = path.relative_to(ROOT).parts
            if (any(part.startswith(".") or part in EXCLUDE for part in parts)
                    or path.suffix.lower() in {".key", ".pem", ".p12", ".log", ".sqlite3"}
                    or not path.is_file()):
                continue
            if path.resolve() != path:
                sys.exit(f"Refusing linked source path: {name}")
            archive.add(path, arcname=name, recursive=False)
        if label:
            data = label.encode("ascii")
            member = tarfile.TarInfo("missourai_django/test-label")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    stream.seek(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH hostname or alias")
    parser.add_argument("suite", choices=("django", "frontend", "billing", "ui"))
    parser.add_argument("--label", help="Dotted Django test module, class or method")
    parser.add_argument("--key", type=Path, default=Path.home() / ".ssh/missourai_diag")
    args = parser.parse_args()
    if args.label and (args.suite != "django" or not re.fullmatch(r"[a-zA-Z_][\w.]*", args.label, re.ASCII)):
        parser.error("--label requires a dotted Django test name")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", args.host):
        parser.error("Invalid SSH host")
    with tempfile.TemporaryFile() as source:
        snapshot(source, args.label)
        return subprocess.call([
            "ssh", "-T", "-o", "IdentitiesOnly=yes", "-o", "ClearAllForwardings=yes",
            "-i", str(args.key.expanduser()), "missourai-diag@" + args.host, "test", args.suite,
        ], stdin=source)


if __name__ == "__main__":
    sys.exit(main())
