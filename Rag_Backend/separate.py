"""Opens PDFs in a separate process with a time limit and a memory limit.

A PDF from outside can be broken, or built to keep a reader busy for ever. The app itself
never opens one. It starts this file, and stops it when the time is up. The memory limit
matters as much: without it, a 3 KB test file filled a 16 GB laptop before its time was up.
"""
import base64
import json
import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock

READ_SECONDS = 60  # A real report of 82 pages took 7 seconds.
PAGE_SECONDS = 20
MEMORY = 1024**3
MOST_LETTERS = 5_000_000  # A 300-page report has about a million.
_one_at_a_time = Lock()  # Many heavy files at once would add up.


class TooSlow(Exception):
    pass


class Unreadable(Exception):
    pass


def _run(job: str, seconds: float, *values):
    # The key isn't needed here, so a PDF that takes over the reader can't get at it.
    env = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    env["OPENBLAS_NUM_THREADS"] = "1"  # Each thread reserves memory.
    try:
        done = subprocess.run(
            [sys.executable, __file__],
            input=json.dumps([job, *values]).encode(),
            capture_output=True,
            check=False,
            timeout=seconds,
            env=env,
        )
        if done.returncode == 0:
            return json.loads(done.stdout)
    except subprocess.TimeoutExpired as e:
        raise TooSlow from e
    except ValueError as e:
        raise Unreadable from e
    raise Unreadable


def read(path: str, most_pages: int) -> dict:
    """Page sizes, text and unseen text. With too many pages, only the sizes."""
    with _one_at_a_time:
        return _run("read", READ_SECONDS, path, most_pages)


@lru_cache(maxsize=32)
def page_png(path: str, number: int) -> bytes | None:
    image = _run("page", PAGE_SECONDS, path, number)
    return base64.b64decode(image) if image else None


def marks(path: str, parts: list[tuple[int, str]]) -> list[list[list[float]]]:
    """The marks for each (page number, text), in the same order."""
    return _run("marks", PAGE_SECONDS, path, parts)


def limit_memory(most: int) -> None:
    """From here on, this process gets no more memory than this. Raises if that fails."""
    if os.name != "nt":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (most, most))
        return
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("times", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("sizes", ctypes.c_size_t * 2),
            ("processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD * 2),
            ("io", ctypes.c_uint64 * 6),
            ("process_memory", ctypes.c_size_t),
            ("others", ctypes.c_size_t * 3),
        ]

    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    windows.CreateJobObjectW.restype = wintypes.HANDLE
    windows.GetCurrentProcess.restype = wintypes.HANDLE
    job = wintypes.HANDLE(windows.CreateJobObjectW(None, None))
    limits = Limits(flags=0x100, process_memory=most)
    size = ctypes.sizeof(limits)
    me = wintypes.HANDLE(windows.GetCurrentProcess())
    if not (
        windows.SetInformationJobObject(job, 9, ctypes.byref(limits), size)
        and windows.AssignProcessToJobObject(job, me)
    ):
        raise ctypes.WinError(ctypes.get_last_error())


def _work(job: str, path: str, *values):
    import pages

    limit_memory(MEMORY)
    if job == "page":
        image = pages.page_png(path, *values)
        return image and base64.b64encode(image).decode()
    if job == "marks":
        return [pages.marks(path, number, text) for number, text in values[0]]
    sizes = pages.page_sizes(path)
    if len(sizes) > values[0]:
        return {"sizes": sizes}
    text = pages.read_pages(path)
    if sum(map(len, text)) > MOST_LETTERS:
        raise ValueError("too much text")
    unseen, checked = pages.unseen(path)
    return {"sizes": sizes, "pages": text, "unseen": unseen, "checked": checked}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    answer = json.dumps(_work(*json.load(sys.stdin.buffer)))
    sys.stdout.buffer.write(answer.encode())
