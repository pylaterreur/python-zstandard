"""Run a command; report memory use; dump Python stacks and stop it before it takes the runner down.

usage: watchdog.py [--max-seconds N] [--min-avail-mib M] -- command...
Fork-only diagnostics, not for merge. Linux only (reads /proc).
"""
import argparse
import os
import signal
import subprocess
import sys
import time


def meminfo():
    vals = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            vals[k] = int(v.split()[0]) // 1024
    return vals


def procs():
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/status") as f:
                st = dict(l.split(":", 1) for l in f if ":" in l)
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode(errors="replace")[:150]
            rss = int(st.get("VmRSS", "0 kB").split()[0]) // 1024
            out.append((rss, int(pid), cmd))
        except (OSError, ValueError):
            pass
    return sorted(out, reverse=True)


def session_of(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
        # Fields after the "(comm)" part: state ppid pgrp session ...
        return int(data.rsplit(")", 1)[1].split()[3])
    except (OSError, ValueError, IndexError):
        return None


def report(tag, t0):
    m = meminfo()
    top = procs()[:6]
    print(f"[watchdog {time.time() - t0:7.1f}s {tag}] MemAvailable={m['MemAvailable']} MiB "
          f"SwapFree={m.get('SwapFree', 0)} MiB Committed_AS={m['Committed_AS']} MiB", flush=True)
    for rss, pid, cmd in top:
        print(f"    rss={rss:6d} MiB pid={pid} {cmd}", flush=True)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-seconds", type=int, default=1500)
    ap.add_argument("--min-avail-mib", type=int, default=1500)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    env = dict(os.environ, PYTHONFAULTHANDLER="1")
    t0 = time.time()
    p = subprocess.Popen(cmd, env=env, start_new_session=True)
    last = 0.0
    peak_used = 0
    while True:
        try:
            rc = p.wait(timeout=5)
            report("exit", t0)
            print(f"[watchdog] command exited with {rc}; lowest MemAvailable seen {peak_used} MiB", flush=True)
            return rc
        except subprocess.TimeoutExpired:
            pass
        m = meminfo()
        peak_used = m["MemAvailable"] if not peak_used else min(peak_used, m["MemAvailable"])
        now = time.time() - t0
        if now - last >= 60:
            report("sample", t0)
            last = now
        if m["MemAvailable"] < a.min_avail_mib or now > a.max_seconds:
            why = "low memory" if m["MemAvailable"] < a.min_avail_mib else "time limit"
            report(f"STOP ({why})", t0)
            # faulthandler (PYTHONFAULTHANDLER=1) prints every thread's stack on SIGABRT.
            # Only the command's own processes: it runs in its own session.
            for rss, pid, cmdline in procs():
                if pid != os.getpid() and session_of(pid) == p.pid:
                    try:
                        os.kill(pid, signal.SIGABRT)
                    except OSError:
                        pass
            time.sleep(10)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.wait()
            print(f"[watchdog] stopped the command ({why})", flush=True)
            return 99


if __name__ == "__main__":
    sys.exit(main())
