"""A/B benchmark for short read_to_iter() chunks (fork-only, not for merge).

usage: bench_short_chunks.py <python-A> <python-B> [reps]
Each measurement runs in a fresh subprocess; A and B are interleaved.
"""
import json
import statistics
import subprocess
import sys

CHILD = r'''
import io, json, os, sys, time
import zstandard as zstd
case, arg = sys.argv[1], json.loads(sys.argv[2])
if case.startswith("short"):
    original = os.urandom(1_000_000)
else:
    rnd = os.urandom(1 << 16)
    lines = [b"%d,%s,%d\n" % (i, rnd[i % 60000: i % 60000 + 24].hex().encode(), i * 7) for i in range(1_200_000)]
    original = b"".join(lines)
frame = zstd.ZstdCompressor(level=arg.get("level", 3)).compress(original)
t0 = time.perf_counter()
if case == "short_iter":
    chunks = list(zstd.ZstdDecompressor().read_to_iter(io.BytesIO(frame), read_size=1, write_size=arg["write_size"]))
    out = b"".join(chunks)
elif case == "short_read1":
    r = zstd.ZstdDecompressor().stream_reader(io.BytesIO(frame), read_size=1)
    chunks = []
    while True:
        c = r.read1(arg["write_size"])
        if not c:
            break
        chunks.append(c)
    out = b"".join(chunks)
elif case == "normal_iter":
    dctx = zstd.ZstdDecompressor()
    for _ in range(10):
        chunks = list(dctx.read_to_iter(io.BytesIO(frame), **arg.get("kw", {})))
    out = b"".join(chunks)
dt = time.perf_counter() - t0
assert out == original
print(json.dumps({"seconds": dt, "chunks": len(chunks), "in": len(frame), "out": len(original)}))
'''

CASES = [
    ("short_iter", {"write_size": 854}, 1),
    ("short_iter", {"write_size": 1}, 1),
    ("short_iter", {"write_size": 2000}, 1),
    ("short_iter", {"write_size": 4096}, 1),
    ("short_iter", {"write_size": 8192}, 1),
    ("short_read1", {"write_size": 854}, 1),
    ("short_read1", {"write_size": 4096}, 1),
    ("normal_iter", {}, None),
    ("normal_iter", {"kw": {"read_size": 8192}}, None),
    ("normal_iter", {"kw": {"read_size": 16384, "write_size": 16384}}, None),
]


def run(py, case, arg):
    out = subprocess.run([py, "-I", "-c", CHILD, case, json.dumps(arg)], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def main():
    a, b = sys.argv[1], sys.argv[2]
    reps = int(sys.argv[3]) if len(sys.argv) > 3 else 7
    for case, arg, fixed_reps in CASES:
        n = fixed_reps or reps
        res = {"A": [], "B": []}
        info = None
        for _ in range(n):
            for label, py in (("A", a), ("B", b)):
                r = run(py, case, arg)
                res[label].append(r["seconds"])
                info = r
        ma, mb = statistics.median(res["A"]), statistics.median(res["B"])
        print(f"{case:12s} {json.dumps(arg):45s} chunks={info['chunks']:8d} in={info['in']:9d} "
              f"A(main)={ma:8.3f}s B(fix)={mb:8.3f}s B/A={mb / ma:6.3f}  A={['%.3f' % x for x in res['A']]} B={['%.3f' % x for x in res['B']]}",
              flush=True)


if __name__ == "__main__":
    main()
