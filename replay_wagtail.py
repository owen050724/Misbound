"""Replay the Wagtail evidence bundled in a Misbound release."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence" / "wagtail"
PLAN = ROOT / "integrations" / "wagtail_bulk" / "reviewed-plan.json"


def replay(out: Path) -> None:
    manifest = EVIDENCE / "SHA256SUMS"
    if not manifest.is_file():
        raise SystemExit("Wagtail evidence is missing. Download the replay ZIP from the release Assets.")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        if sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise SystemExit(f"Checksum mismatch: {name}")

    if out.exists():
        raise SystemExit(f"Output already exists: {out}. Choose a new directory with --out.")
    out.mkdir(parents=True)
    for candidate, folder, verdict, expected_code in (
        ("after", "verify", "VERIFIED", 0),
        ("extra", "verify-extra", "BLOCKED", 1),
    ):
        dest = out / folder
        result = subprocess.run([
            sys.executable, "-E", "-s", "-S", "-B", "-m", "misbound", "verify", "--plan", PLAN,
            "--before", EVIDENCE / "before.json", "--after", EVIDENCE / f"{candidate}.json", "--out", dest,
        ], cwd=ROOT, check=False)
        if result.returncode != expected_code:
            raise SystemExit(f"{candidate}: expected {verdict} (exit {expected_code}), got exit {result.returncode}")
        for filename in ("verification.json", "verification.html"):
            if (dest / filename).read_bytes() != (EVIDENCE / folder / filename).read_bytes():
                raise SystemExit(f"Report differs from CI: {folder}/{filename}")
        print(f"{candidate}: {verdict} ({expected_code}); JSON and HTML match CI byte for byte.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("wagtail-replay"),
                        help="New output directory for the regenerated reports")
    replay(parser.parse_args().out.resolve())
