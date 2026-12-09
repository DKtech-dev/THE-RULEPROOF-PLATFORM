"""Run per-file analyses in isolated worker processes.

Untrusted rule files can be pathological: a rule may exhaust memory or keep a worker busy in
code that cooperative deadlines cannot interrupt. Each file is analysed in a spawned worker with
an optional address-space limit (Linux). The parent enforces a hard deadline per file. When a
worker dies or is killed, the files that were in flight are retried one at a time, so that only
the file that caused the failure is reported as undetermined.
"""
from __future__ import annotations

import multiprocessing
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

_STATE = {}


def _init(kind, cfg, extra, memory_mib):
    import os
    # The parent reports every worker failure as an undetermined row; worker tracebacks
    # (for example interpreter MemoryError during start-up) would only add noise.
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 2)
    if memory_mib:
        import resource
        limit = memory_mib * 1024 ** 2
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    _STATE.update(kind=kind, cfg=cfg, extra=extra)
    if kind == "repair" and extra.get("benign"):
        from .cli import _loaded_events
        _STATE["events"] = _loaded_events(extra["benign"], extra.get("max_events"))


def _analyse(rule, cfg):
    from . import analyses
    kind, extra = _STATE["kind"], _STATE["extra"]
    if kind == "check":
        return analyses.check(rule, cfg)
    if kind == "exclusions":
        return analyses.exclusions(rule, cfg)
    if kind == "repair":
        from . import repair
        return repair.review(rule, _STATE.get("events", []), cfg, extra.get("profile"),
                             fractions=extra["fractions"], time_field=extra["time_field"],
                             max_alert_rate=extra.get("max_alert_rate"))
    if kind == "_hog":                # test hook: a task that allocates far beyond its memory cap
        block = bytearray(extra.get("bytes", 1 << 30))
        return {"path": rule.path, "allocated": len(block)}
    if kind == "_sleep":              # test hook: a task that cooperative deadlines cannot stop
        import time
        time.sleep(extra.get("sleep", 0))
        return {"path": rule.path, "slept": True}
    raise ValueError(kind)


def _task(path, seconds):
    from . import clear_caches
    from .limits import WallTimeout, wall_limit
    from .sigma import Rule, load_rules
    rows = []
    try:
        with wall_limit(seconds):
            rules = load_rules(path)
    except WallTimeout:
        rules = [Rule(path=path, doc={}, error="wall-clock timeout while loading")]
    for rule in rules:
        clear_caches()
        try:
            with wall_limit(seconds) as deadline:
                rows.append(_analyse(rule, dict(_STATE["cfg"], deadline=deadline)))
        except WallTimeout:
            rows.append(undetermined(_STATE["kind"], path, "wall-clock timeout"))
        except MemoryError:
            clear_caches()
            rows.append(undetermined(_STATE["kind"], path, "worker memory limit reached"))
    return rows


def undetermined(kind, path, reason):
    row = {"path": path, "error": reason}
    if kind == "check":
        row["rule_satisfiable"] = {"status": "UNKNOWN", "reasons": [reason]}
    elif kind == "repair":
        row.update(decision="ABSTAIN", candidates=[], reasons=[reason])
    else:
        row["verdict"] = "UNDETERMINED"
    return row


def _pool(jobs, kind, cfg, extra, memory_mib):
    return ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("spawn"),
                               initializer=_init, initargs=(kind, cfg, extra, memory_mib))


def _kill(executor):
    for process in list(getattr(executor, "_processes", {}).values()):
        if process.is_alive():
            process.kill()


def run(paths, kind, cfg, *, jobs, seconds, memory_mib=None, extra=None, file_seconds=None):
    """Analyse every file and return rows in input order."""
    extra = extra or {}
    hard = file_seconds or max(120.0, seconds * 10)
    results = {}
    queue = list(dict.fromkeys(paths))
    solo = set()                      # files retried alone after a pool failure
    while queue:
        suspects = [p for p in queue if p in solo]
        if suspects:                  # a suspect runs alone, so a crash identifies it exactly
            batch, width = [suspects[0]], 1
            queue = [p for p in queue if p != suspects[0]]
        else:
            batch, queue, width = queue, [], jobs
        executor = _pool(width, kind, cfg, extra, memory_mib)
        futures = {}
        try:
            # Submit at most `width` files at a time. ProcessPoolExecutor reports a call as running
            # once it enters its internal call queue, before a worker takes it; with more submitted
            # files than workers, the hard deadline could start (and blame) a file that has not run.
            waiting = list(batch)
            started = {}
            pending = set()

            def top_up():
                while waiting and len(pending) < width:
                    try:
                        future = executor.submit(_task, waiting[0], seconds)
                    except BrokenProcessPool:       # a crash broke the pool: retry the rest later
                        queue.extend(waiting)
                        waiting.clear()
                        return
                    futures[future] = waiting.pop(0)
                    pending.add(future)
            top_up()
            while pending:
                done, pending = wait(pending, timeout=1.0, return_when=FIRST_COMPLETED)
                for future in done:
                    path = futures[future]
                    try:
                        results[path] = future.result()
                    except BrokenProcessPool:
                        if path in solo:
                            results[path] = [undetermined(kind, path, "analysis worker crashed (memory or signal)")]
                        else:
                            solo.add(path)
                            queue.append(path)
                    except Exception as exc:  # noqa: BLE001 - a worker failure is a result, not a crash
                        results[path] = [undetermined(kind, path, f"analysis worker failed: {type(exc).__name__}")]
                now = time.monotonic()
                for future in pending:
                    if future.running():
                        started.setdefault(future, now)
                        if now - started[future] > hard:
                            path = futures[future]
                            results[path] = [undetermined(kind, path, f"file exceeded the {hard:.0f}-second worker limit")]
                            _kill(executor)
                            queue.extend(futures[f] for f in pending if f is not future and futures[f] not in results)
                            queue.extend(waiting)
                            waiting.clear()
                            pending = set()
                            break
                else:
                    top_up()
        finally:
            if queue:
                _kill(executor)
            executor.shutdown(wait=True, cancel_futures=True)
        queue = [p for p in dict.fromkeys(queue) if p not in results]
    return [row for path in paths for row in results.get(path, [undetermined(kind, path, "not analysed")])]
