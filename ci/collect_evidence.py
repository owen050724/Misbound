"""Export the current integration evidence without loading a review plan."""

import argparse
from pathlib import Path

from misbound.reports import write_json
from misbound.sqlite_demo import _run_scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Path to the output JSON")
    args = parser.parse_args()
    write_json(args.out, _run_scenario("after", case_missing=True))


if __name__ == "__main__":
    main()
