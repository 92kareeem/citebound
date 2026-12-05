"""Mutual exclusion for index publication within one process.

THE BUG THIS GUARDS AGAINST
---------------------------
Publishing a document is a read-modify-write over the WHOLE index: load the
current version's chunks and vectors, merge one document in, write a new
version, move the pointer. Two writers running that concurrently can each
read version v10, each build their own v11, and each publish — and one
user's document silently disappears. No error is raised, nothing is logged,
and the document's registry row still says INDEXED. It is the worst shape of
bug this system can have.

A plain `threading.RLock` closes this for every request this process serves,
because there is exactly one process, one filesystem, and one writer at a
time. `index_store.publish`'s compare-and-set on the version pointer is the
second, independent defence: it catches the case where two callers enter the
critical section in quick succession under lock contention this simple lock
cannot fully serialize (e.g. a retried request), and the loser is retried on
the new head rather than overwriting it.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

_process_lock = threading.RLock()


@contextmanager
def index_publication_lock() -> Iterator[None]:
    """Hold exclusive publication rights for the duration of the block."""
    with _process_lock:
        yield
