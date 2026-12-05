"""The process-level publication lock.

The bug it guards against: two writers racing a read-modify-write over the
whole index can each base a new version on the same old one, and whichever
publishes second silently erases the other's document. These tests prove two
threads cannot be inside the critical section at once, and that the lock is
reentrant (a delete publishes a new version while the caller already holds
one).
"""

from __future__ import annotations

import threading
import time

from app.rag import index_lock


def test_two_threads_cannot_hold_the_lock_at_once() -> None:
    inside = threading.Event()
    overlap = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with index_lock.index_publication_lock():
            inside.set()
            release.wait(timeout=2)

    t = threading.Thread(target=holder)
    t.start()
    assert inside.wait(timeout=2), "first thread never entered the lock"

    def contender() -> None:
        with index_lock.index_publication_lock():
            pass
        overlap.set()

    c = threading.Thread(target=contender)
    c.start()
    # The contender must still be waiting a moment later: it cannot have
    # entered while the holder is inside.
    time.sleep(0.05)
    assert not overlap.is_set(), "a second thread entered the lock while held"

    release.set()
    t.join(timeout=2)
    c.join(timeout=2)
    assert overlap.is_set(), "the contender never got the lock after release"


def test_the_lock_is_reentrant() -> None:
    """A delete publishes a new version while the caller already holds the
    lock; a non-reentrant lock would deadlock the same thread against itself."""
    entered_inner = False
    with index_lock.index_publication_lock(), index_lock.index_publication_lock():
        entered_inner = True
    assert entered_inner
