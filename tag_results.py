"""Apply recorded outcomes to 1Password items. No local state or sign-in checks."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

TAGS = ("Login succeeded", "Login failed", "Automated check was unsuccessful")
FIELDS = ["item_id", "result", "checked_at"]
ID = re.compile(r"[a-z2-7]{26}")


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Missing time zone")
    return dt.astimezone(timezone.utc)


def read_results(path):
    results = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError("Expected only item_id,result,checked_at")
        for row in reader:
            try:
                key, result, when = (row[k].strip() for k in FIELDS)
                checked = timestamp(when)
                if (None in row or not ID.fullmatch(key) or result not in TAGS
                        or checked > datetime.now(timezone.utc) or key in results):
                    raise ValueError
            except (ValueError, AttributeError, OverflowError):
                raise ValueError(f"Invalid or duplicate result at line {reader.line_num}") from None
            results[key] = result, checked
    return results


def snapshot(keys=None):
    proc = subprocess.run(["op", "item", "list", "--format=json"],
                          capture_output=True, timeout=180)
    if proc.returncode:
        raise RuntimeError("1Password list failed. Check app authorization and vault access.")
    items = {}
    for item in json.loads(proc.stdout):
        key = item["id"]
        if keys is not None and key not in keys:
            continue
        if key in items:
            raise ValueError("Ambiguous item ID")
        vault = item["vault"]["id"]
        if not ID.fullmatch(vault):
            raise ValueError("Unexpected vault ID")
        items[key] = (vault, item["category"], timestamp(item["updated_at"]),
                      item.get("tags", []))
    return items


def count_items():
    items = snapshot()
    counts = Counter(row[1] for row in items.values())
    print(f"Active items {len(items)} | Vaults {len({row[0] for row in items.values()})}")
    print(f"Login {counts['LOGIN']} | Password {counts['PASSWORD']} | Combined {counts['LOGIN'] + counts['PASSWORD']}")
    inventory = Path(__file__).resolve().parent / "data" / "inventory.json"
    if inventory.exists():
        local = {i["id"]: i["category"] for i in json.loads(inventory.read_text(encoding="utf8"))}
        print(f"Live only {len(items.keys() - local.keys())} | Local only {len(local.keys() - items.keys())} | "
              f"Category changes {sum(items[k][1] != local[k] for k in items.keys() & local.keys())}")


def plan(results, items):
    changes = {}
    skipped = 0
    for key, (wanted, checked) in results.items():
        if key not in items:
            raise ValueError(f"{key} is missing or inaccessible")
        vault, category, modified, tags = items[key]
        if category not in {"LOGIN", "PASSWORD"}:
            raise ValueError(f"{key} is not a Login or Password item")
        if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
            raise ValueError("Unexpected tag format")
        if [t for t in tags if t in TAGS] == [wanted]:
            skipped += 1
            continue
        if modified > checked:
            raise ValueError(f"{key} was edited after the recorded check")
        # The CLI replaces the whole tag list and uses commas as separators.
        if any(not t or t.strip() != t or any(c in t for c in ',\r\n"')
               or (t.casefold() in {x.casefold() for x in TAGS} and t not in TAGS)
               for t in tags):
            raise ValueError(f"{key} has tags that cannot safely round-trip")
        changes[key] = (vault, [t for t in tags if t not in TAGS] + [wanted])
    return changes, skipped


def edit(key, vault, tags):
    proc = subprocess.run(["op", "item", "edit", key, "--vault", vault,
                           "--tags=" + ",".join(tags)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    if proc.returncode:
        raise RuntimeError(f"Tag edit failed for {key}. Check permissions and rerun.")


def sync(results, apply):
    if not results:
        print("No results supplied. No 1Password access needed.")
        return
    initial = snapshot(results)
    changes, skipped = plan(results, initial)
    print(f"Already tagged {skipped} | Proposed changes {len(changes)}", flush=True)
    if not apply:
        print("Preview only. No writes.")
        return
    keys = list(changes)
    for start in range(0, len(keys), 20):
        group = keys[start:start + 20]
        if start and snapshot(group) != {k: initial[k] for k in group}:
            raise RuntimeError("Vault data changed. Stopped before the next batch.")
        for key in group:
            edit(key, *changes[key])
        after = snapshot(group)
        for key in group:
            vault, tags = changes[key]
            if key not in after or after[key][0] != vault or sorted(after[key][3]) != sorted(tags):
                raise RuntimeError(f"Tag verification failed for {key}")
        print(f"Verified {start + len(group)} of {len(keys)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="?")
    parser.add_argument("--count", action="store_true", help="Count active items without writing tags")
    parser.add_argument("--apply", action="store_true", help="Write and verify tags")
    args = parser.parse_args()
    if args.count and (args.csv or args.apply):
        parser.error("--count must be used alone")
    if not args.count and not args.csv:
        parser.error("Provide a CSV file or --count")
    try:
        if args.count:
            count_items()
        else:
            sync(read_results(args.csv), args.apply)
    except (OSError, csv.Error, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"Stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
