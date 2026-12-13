"""Isolate the allocator pattern behind slow read_to_iter(read_size=1, write_size=854) on macOS.

Each case runs in a fresh subprocess: N times, allocate a block, optionally shrink it
with realloc, and keep it alive (as read_to_iter's list of 1-byte chunks does).
"""
import ctypes
import ctypes.util
import json
import subprocess
import sys
import time

N = 1_000_000
CASES = [
    ("malloc_only", 34, None),
    ("malloc_only", 887, None),
    ("malloc_realloc", 887, 34),
    ("malloc_realloc", 4129, 34),
    ("malloc_realloc", 600, 34),
    ("malloc_realloc", 520, 34),
    ("malloc_realloc", 1100, 34),
]


def run(kind, size, shrink):
    libc = ctypes.CDLL(ctypes.util.find_library("c"))
    libc.malloc.restype = ctypes.c_void_p
    libc.malloc.argtypes = [ctypes.c_size_t]
    libc.realloc.restype = ctypes.c_void_p
    libc.realloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.free.argtypes = [ctypes.c_void_p]
    keep = [0] * N
    malloc, realloc = libc.malloc, libc.realloc
    t0 = time.perf_counter()
    moved = 0
    for i in range(N):
        p = malloc(size)
        if shrink is not None:
            q = realloc(p, shrink)
            moved += q != p
            p = q
        keep[i] = p
    dt = time.perf_counter() - t0
    for p in keep:
        libc.free(p)
    return {"case": kind, "size": size, "shrink_to": shrink, "seconds": round(dt, 3), "moved": moved}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        kind, size, shrink = sys.argv[1], int(sys.argv[2]), json.loads(sys.argv[3])
        print(json.dumps(run(kind, size, shrink)), flush=True)
    else:
        print(f"python {sys.version.split()[0]} {sys.platform}", flush=True)
        for kind, size, shrink in CASES:
            subprocess.run([sys.executable, __file__, kind, str(size), json.dumps(shrink)], check=True)
