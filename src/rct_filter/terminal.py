"""Purpose: Present scoring progress and results and handle interruption.
Inputs: Record totals, final scores and the interrupt signal.
Outputs: English terminal output and a cooperative stop event.
Depends: recipe and Python standard library.
"""

import shlex
import signal
import sys
from contextlib import contextmanager
from threading import Event, current_thread, main_thread

from . import recipe


def progress(total):
    done = 0

    def advance():
        nonlocal done
        done += 1
        if not sys.stdout.isatty() and done != total:
            return
        width = 24 * done // total
        print(
            f"\r[{'█' * width:<24}] {done:,} / {total:,}",
            end="\n" if done == total else "",
            flush=True,
        )

    return advance


@contextmanager
def interrupt():
    stop = Event()
    if current_thread() is not main_thread():
        yield stop
        return
    previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        yield stop
    finally:
        signal.signal(signal.SIGINT, previous)


def summary(folder, scores):
    bins = [0] * 10
    for value in scores.values():
        bins[min(9, int(value * 10))] += 1
    chart = "".join("▁▂▃▄▅▆▇█"[round(7 * count / max(bins))] for count in bins)
    print(f"0.0 {chart} 1.0   Higher = more like an RCT report")
    print(f"Saved to {folder}/  (all scores: RIS and CSV, method report)")
    cutoff = "<0 to 1>"
    if recipe.ACCURACY:
        missed, trials = recipe.ACCURACY
        cutoff = str(recipe.RECOMMENDED_CUTOFF)
        print(
            f"Recommended cutoff {cutoff}: chosen after testing, missed {missed:,} of {trials:,}\ntrial reports."
        )
    print(f"Next: rct-filter split {shlex.quote(str(folder))} --cutoff {cutoff}")
