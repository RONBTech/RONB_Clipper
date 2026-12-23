"""Stopping work that nobody wants any more.

When a person deletes a clip or a video while it is being made, the work on it should end within a moment and not run on
for minutes. The thread doing the work says how to find out whether it is still wanted (`watching`), and the slow parts
ask now and then (`check`), or run their programs with `run`, which ends the program as well."""

import contextlib
import subprocess
import threading
import time
from typing import Any

_here = threading.local()
EVERY = 0.3  # seconds between two looks while a program runs


class Stopped(BaseException):
    """This work is no longer wanted. Not an Exception on purpose: many steps carry on after an ordinary error (a clip
    with a plainer frame is better than no clip), and none of them should carry on after this."""


@contextlib.contextmanager
def watching(unwanted):
    """While this is open, work on this thread stops as soon as unwanted() is true."""
    before = getattr(_here, "unwanted", None)
    _here.unwanted = unwanted
    try:
        yield
    finally:
        _here.unwanted = before


def check():
    """Stop here if the work is no longer wanted."""
    unwanted = getattr(_here, "unwanted", None)
    if unwanted and unwanted():
        raise Stopped


def run(command, *, input=None, timeout=None, capture_output=False, **how) -> Any:  # noqa: A002 - as subprocess.run has it
    """subprocess.run, except that the program is ended when its work is no longer wanted."""
    if not getattr(_here, "unwanted", None):
        return subprocess.run(command, input=input, timeout=timeout, capture_output=capture_output, **how)
    check()
    if capture_output:
        how.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        how["stdin"] = subprocess.PIPE
    until = None if timeout is None else time.monotonic() + timeout
    with subprocess.Popen(command, **how) as program:
        try:
            while True:
                try:
                    out, err = program.communicate(input, timeout=EVERY)
                    return subprocess.CompletedProcess(command, program.returncode, out, err)
                except subprocess.TimeoutExpired:
                    input = None  # noqa: A001 - it is being sent already
                    check()
                    if until is not None and time.monotonic() > until:
                        raise subprocess.TimeoutExpired(command, timeout or 0) from None
        except BaseException:
            program.kill()
            raise
