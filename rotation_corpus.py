"""Offline operation coverage and source regression. Only registered files are opened."""
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import rotation_recording as evidence
from rotation_operations import operation_keys, ACTIONS


class Coverage:
    def __init__(self):
        self.sites = defaultdict(set)
        self.patterns = defaultdict(set)

    def add(self, site, trace):
        site = site.lower().removeprefix("www.")
        pattern = tuple(operation_keys(trace))
        for key in pattern:
            self.sites[key].add(site)
        self.patterns[pattern].add(site)

    def measure(self, site, trace):
        site = site.lower().removeprefix("www.")
        pattern = tuple(operation_keys(trace))
        unseen = {key for key in pattern if not self.sites.get(key) or self.sites[key] == {site}}
        exact = self.patterns.get(pattern, ())
        return (sum(key not in unseen for key in pattern), len(pattern), unseen,
                len(exact) - (site in exact))


def describe_coverage(index, site, trace):
    reused, total, unseen, exact = index.measure(site, trace)
    decisions = sum(len(ACTIONS.intersection(trace.screens[src])) > 1 for src, _, _ in trace.steps)
    print(site, f"{reused}/{total} actions seen on other sites,", exact, "matching sequences,",
          decisions, "steps with recorded alternatives")
    for action, fields in sorted(unseen):
        print("Unshared", action, *fields)


def rebuild(db, target=0):
    sources = db.execute("SELECT path,recording FROM sources ORDER BY path").fetchall()
    if not sources:
        raise evidence.Unrecorded("no registered sources")
    started = perf_counter()
    index = Coverage()
    failures = 0
    count = max(target, len(sources))
    for i in range(count):
        path, key = sources[i % len(sources)]
        try:
            trace, data = evidence.read(Path(path))
            if trace.run != key:
                raise evidence.Unrecorded("derived sequence changed")
            index.add(data["site"], trace)
        except evidence.Unrecorded as exc:
            if not failures:
                print("UNRECORDED", key, str(exc))
            failures += 1
    print(len(sources), "sources,", count, "imports,", len(index.sites),
          "distinct operations,", failures, "failures,", round(perf_counter()-started, 2), "seconds")
    if failures:
        raise evidence.Unrecorded("source regression")
    return index
