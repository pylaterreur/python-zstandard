"""Diagnose the slow read_to_iter(read_size=1) hypothesis examples (fork-only probe).

Runs each case in a fresh subprocess and prints wall time and peak RSS.
"""
import io
import json
import os
try:
    import resource
except ImportError:  # Windows
    resource = None
import subprocess
import sys
import time

CASES = [
    ("bytesio_read1_loop", {}),
    ("read_to_iter", {"write_size": 854}),
    ("read_to_iter", {"write_size": 1}),
    ("read_to_iter", {"write_size": 4096}),
    ("read_to_iter_join", {"write_size": 854}),
    ("copy_stream", {"write_size": 854}),
] + [("read_to_iter", {"write_size": ws}) for ws in (200, 400, 470, 480, 600, 975, 1000, 1100, 2000, 16384, 131072)]


def peak_rss_mib():
    if resource is None:
        return float("nan")
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / (1 << 20) if sys.platform == "darwin" else r / 1024


def run_case(name, kw):
    import zstandard as zstd

    original = os.urandom(1_000_000)
    frame = zstd.ZstdCompressor(level=1).compress(original)
    base = peak_rss_mib()
    t0 = time.perf_counter()
    if name == "bytesio_read1_loop":
        src = io.BytesIO(frame)
        chunks = []
        while True:
            b = src.read(1)
            if not b:
                break
            chunks.append(b)
        n = len(chunks)
    elif name == "read_to_iter":
        chunks = list(zstd.ZstdDecompressor().read_to_iter(io.BytesIO(frame), read_size=1, **kw))
        n = len(chunks)
        assert b"".join(chunks) == original
    elif name == "read_to_iter_join":
        out = bytearray()
        n = 0
        for c in zstd.ZstdDecompressor().read_to_iter(io.BytesIO(frame), read_size=1, **kw):
            out += c
            n += 1
        assert out == original
    elif name == "copy_stream":
        dest = io.BytesIO()
        zstd.ZstdDecompressor().copy_stream(io.BytesIO(frame), dest, read_size=1, **kw)
        n = 0
        assert dest.getvalue() == original
    dt = time.perf_counter() - t0
    return {"case": name, **kw, "backend": zstd.backend, "seconds": round(dt, 3),
            "chunks": n, "rss_base_mib": round(base, 1), "rss_peak_mib": round(peak_rss_mib(), 1)}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        name = sys.argv[1]
        kw = json.loads(sys.argv[2])
        print(json.dumps(run_case(name, kw)), flush=True)
    else:
        print(f"python {sys.version.split()[0]} {sys.platform} devmode={sys.flags.dev_mode}", flush=True)
        for name, kw in CASES:
            subprocess.run([sys.executable] + (["-X", "dev"] if sys.flags.dev_mode else [])
                           + [__file__, name, json.dumps(kw)], check=True)
