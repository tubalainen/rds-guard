"""The channelizer's per-station DSP against the FFT version it replaced
(issue #135): the low-pass is now computed only for the samples the
decimation keeps, and the frequency shift comes from a table. The output
must be the same, block for block, at the RTL-SDR's and the Airspy's rates."""

import numpy as np
import pytest

import channelizer as c


class FftReference(c._StationDSP):
    """_StationDSP.demod as it was until the change: FFT low-pass of every
    sample, then every decim-th kept; np.exp for the shift of every block."""

    def __init__(self, delta_f, fs):
        super().__init__(delta_f, fs, pipe=False)
        size = 1
        while size < c._BLOCK + c._NTAPS - 1:
            size <<= 1
        self._fft_size = size
        h = np.zeros(size, dtype=np.complex64)
        h[:c._NTAPS] = c._make_lpf(c._LPF_CUTOFF, fs)
        self._H = np.fft.fft(h)

    def demod(self, z):
        n = len(z)
        angles = self._phase + self._phase_inc * np.arange(n, dtype=np.float64)
        zb = z * np.exp(1j * angles).astype(np.complex64)
        self._phase = (self._phase + self._phase_inc * n) % (2.0 * np.pi)
        ext = np.concatenate([self._overlap, zb])
        x = np.zeros(self._fft_size, dtype=np.complex64)
        x[:len(ext)] = ext
        y = np.fft.ifft(np.fft.fft(x) * self._H).astype(np.complex64)
        filtered = y[c._NTAPS - 1:c._NTAPS - 1 + n]
        self._overlap = zb[-(c._NTAPS - 1):]
        decimated = filtered[::self._decim]
        if len(decimated) == 0:
            return None
        z_ext = np.concatenate([[self._prev_z], decimated])
        disc = np.angle(z_ext[1:] * np.conj(z_ext[:-1])).astype(np.float32)
        self._prev_z = decimated[-1]
        if self._rs is not None:
            disc = self._rs.process(disc) * np.float32(self._rs_scale)
            if len(disc) == 0:
                return None
        return disc


def old_iq_from_u8(raw):
    iq = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 127.5) / 127.5
    return (iq[0::2] + 1j * iq[1::2]).astype(np.complex64)


def old_iq_from_s16(raw):
    a = np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<i2").astype(np.float32) / 32768.0
    return (a[0::2] + 1j * a[1::2]).astype(np.complex64)


def station(n, offset_hz, fs, seed=0):
    """One FM station (1 kHz tone, pilot, an RDS-like subcarrier, 75 kHz
    deviation) at offset_hz, with a little noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fs
    bits = np.repeat(rng.choice([-1.0, 1.0], size=n // 2000 + 1), 2000)[:n]
    mpx = (0.8 * np.sin(2 * np.pi * 1000 * t) + 0.09 * np.sin(2 * np.pi * 19_000 * t)
           + 0.05 * bits * np.sin(2 * np.pi * 57_000 * t))
    z = 0.4 * np.exp(1j * (2 * np.pi * offset_hz * t + 2 * np.pi * np.cumsum(75_000 * mpx) / fs))
    return z + 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))


def adc(z, fs):
    """Through the dongle's ADC: 8-bit for the RTL-SDR, 16-bit for an Airspy."""
    if fs == c._FS:
        out = np.empty(2 * len(z), dtype=np.uint8)
        out[0::2] = np.clip(np.round(z.real * 127.5 + 127.5), 0, 255)
        out[1::2] = np.clip(np.round(z.imag * 127.5 + 127.5), 0, 255)
        return c.iq_from_u8(out.tobytes())
    out = np.empty(2 * len(z), dtype="<i2")
    out[0::2] = np.clip(np.round(z.real * 32768), -32768, 32767)
    out[1::2] = np.clip(np.round(z.imag * 32768), -32768, 32767)
    return c.iq_from_s16(out.tobytes())


def run(dsp, z, sizes):
    out, i = [], 0
    for n in sizes:
        m = dsp.demod(z[i:i + n])
        i += n
        if m is not None:
            out.append(m)
    return np.concatenate(out)


@pytest.mark.parametrize("fs", [c._FS, 2_500_000, 3_000_000])
@pytest.mark.parametrize("offset", [300_000, -700_000])
def test_the_output_is_that_of_the_fft_version(fs, offset):
    # Full blocks, as the Channelizer reads, and one odd length in between
    # (the table is made again, the phase must carry over)
    sizes = [c._BLOCK] * 4 + [5_003] + [c._BLOCK] * 3
    z = adc(station(sum(sizes), offset, fs), fs)
    new = run(c._StationDSP(offset, fs, pipe=False), z, sizes)
    ref = run(FftReference(offset, fs), z, sizes)
    assert len(new) == len(ref) > 0
    assert np.max(np.abs(ref)) > 1.0                 # a real signal came out
    diff = np.angle(np.exp(1j * (new.astype(np.float64) - ref)))
    # The first outputs come from a filter still filled with zeros: there the
    # signal is near 0 and the FFT version's rounding noise sets the angle
    # (up to 22 samples with the Airspy's resampler). After that, the same.
    settle = 64
    assert np.max(np.abs(diff[settle:])) < 1e-5


def test_an_empty_block_gives_nothing():
    assert c._StationDSP(0, pipe=False).demod(np.zeros(0, np.complex64)) is None


def test_iq_from_u8_is_unchanged_for_every_pair():
    k = np.arange(65536)
    raw = np.empty(2 * len(k), dtype=np.uint8)
    raw[0::2], raw[1::2] = k & 0xFF, k >> 8
    raw = raw.tobytes()
    new = c.iq_from_u8(raw)
    assert new.dtype == np.complex64
    assert np.array_equal(new, old_iq_from_u8(raw))
    assert len(c.iq_from_u8(raw[:7])) == 3           # an odd byte is left out


def test_iq_from_s16_is_unchanged():
    rng = np.random.default_rng(3)
    raw = rng.integers(-32768, 32768, 4002, dtype=np.int16).astype("<i2").tobytes() + b"\1"
    new = c.iq_from_s16(raw)
    assert new.dtype == np.complex64
    assert np.array_equal(new, old_iq_from_s16(raw))
