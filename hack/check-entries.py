#!/usr/bin/env python3
"""Enforce the constraints that make an entry safe to load into a stranger's cluster.

`lore validate-kb` checks OKF conformance — that an entry is well-formed. This checks
the things specific to a COMMONS bundle, which validate-kb has no opinion about because
they are legitimate in a private catalog:

  - type must be Playbook          (Incident requires a resource; nothing here has one)
  - resource must be absent        (a resource claims a workload the reader does not have,
                                    and is what would let the entry fire instant recall)
  - a `# Not covered` section      (a generic playbook is most dangerous at its edges)
  - last_validated must be present and a real date

Run it exactly as CI does:

    python3 hack/check-entries.py playbooks
"""

import datetime
import pathlib
import re
import sys

RESERVED = {"index.md", "log.md", "readme.md"}


def parse_frontmatter(text):
    """Return the frontmatter block, or None when the file has none."""
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    return None if end == -1 else text[3:end]


def check(path):
    """Return a list of human-readable problems for one entry file."""
    problems = []
    text = path.read_text(encoding="utf-8")

    fm = parse_frontmatter(text)
    if fm is None:
        return ["no YAML frontmatter — every entry needs the OKF field block"]

    def field(name):
        m = re.search(rf"^{name}:\s*(.+?)\s*$", fm, re.M)
        return m.group(1).strip().strip("\"'") if m else None

    entry_type = field("type")
    if entry_type != "Playbook":
        problems.append(
            f"type = {entry_type!r}, must be Playbook — Incident requires a resource, "
            "and nothing in a commons bundle is anchored to one workload"
        )

    if field("resource") is not None:
        problems.append(
            "has a `resource:` field — it claims a namespace/workload the reader does not "
            "have, and it is what would let this entry fire instant recall. Remove it; if "
            "the knowledge is workload-specific it belongs in your own catalog, not here"
        )

    if not re.search(r"^#+\s*Not covered\s*$", text, re.M | re.I):
        problems.append(
            "no `# Not covered` section — every entry must name the adjacent failure "
            "classes it does NOT explain, because a generic playbook is most dangerous "
            "where it looks applicable and is not"
        )

    lv = field("last_validated")
    if not lv:
        problems.append("no `last_validated` — it records when a human last confirmed this")
    else:
        try:
            datetime.date.fromisoformat(lv)
        except ValueError:
            problems.append(f"last_validated = {lv!r} is not an ISO date (YYYY-MM-DD)")

    if not field("title"):
        problems.append("no `title`")
    if not field("description"):
        problems.append("no `description`")
    if not field("tags"):
        problems.append("no `tags` — tags are how an operator's alert name finds this entry")

    return problems


def main():
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "playbooks")
    if not root.is_dir():
        sys.exit(f"check-entries: {root} is not a directory")

    files = sorted(p for p in root.rglob("*.md") if p.name.lower() not in RESERVED)
    if not files:
        # A glob that matches nothing must fail, not silently report success — the
        # whole point of this gate is that it is checking something.
        sys.exit(f"check-entries: found no entry files under {root} — checking nothing")

    failed = 0
    for path in files:
        for problem in check(path):
            print(f"error\t{path}\t{problem}")
            failed += 1

    if failed:
        sys.exit(f"\ncheck-entries: {failed} problem(s) across {len(files)} entries")
    print(f"check-entries: {len(files)} entries OK")


if __name__ == "__main__":
    main()
