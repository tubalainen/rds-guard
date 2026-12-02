"""How much of one CPU core the channelizer needs on this computer.

In the satellite image:

    docker compose exec rds-guard python3 bench_channelizer.py

It runs the channelizer's own code on made-up IQ (no dongle needed, the
satellite may keep running) and prints, one line per step, the time per IQ
block and the share of one core at the receiver's rate. The channelizer is
one thread: above 100 % it cannot keep up, IQ is lost and redsea decodes
little or nothing ("Only x of y MS/s arrive").
"""

import argparse
import os
import platform
import sys
import time

# From the repository (tools/ next to satellite/); in the image all is in /app
_SAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "satellite")
if os.path.isdir(_SAT):
    sys.path.insert(0, _SAT)


def say(msg):
    print(msg, file=sys.stderr, flush=True)


def per_block(fn, n):
    fn()                                   # first call: tables, caches
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) / n


def main(argv=None):
    import numpy as np

    import channelizer as c

    ap = argparse.ArgumentParser(prog="python3 bench_channelizer.py",
                                 description="The channelizer's CPU cost per station")
    ap.add_argument("--rate", type=int, default=c._FS,
                    help="sample rate in S/s (default: the RTL-SDR's 2394000; "
                         "an Airspy: 2500000 or 3000000)")
    ap.add_argument("--blocks", type=int, default=300, help="blocks to time (default 300)")
    args = ap.parse_args(argv)

    fs = args.rate
    stations, block = c.make_stations([300_000], fs, pipe=False)
    per_sec = fs / block
    rtl = fs == c._FS
    bps = 2 if rtl else 4
    to_iq = c.iq_from_u8 if rtl else c.iq_from_s16
    rng = np.random.default_rng(1)
    raw = rng.integers(0, 256, bps * block, dtype=np.uint8).tobytes()
    z = to_iq(raw)

    say(f"{platform.machine()}, Python {platform.python_version()}, numpy {np.__version__}")
    say(f"{fs / 1e6:.3f} MS/s, {block} samples per block, {per_sec:.1f} blocks/s")
    t_iq = per_block(lambda: to_iq(raw), args.blocks)
    say(f"IQ conversion   {t_iq * 1e3:7.3f} ms/block  {t_iq * per_sec * 100:6.1f} % of one core")
    st = stations[0]
    t_st = per_block(lambda: st.demod(z), args.blocks)
    say(f"one station     {t_st * 1e3:7.3f} ms/block  {t_st * per_sec * 100:6.1f} % of one core")
    for n in (1, 2, 3, 4, 6):
        share = (t_iq + n * t_st) * per_sec * 100
        verdict = "ok" if share < 70 else "tight" if share < 100 else "TOO SLOW"
        say(f"{n} station(s)    {share:6.1f} % of one core  {verdict}")


if __name__ == "__main__":
    main()
