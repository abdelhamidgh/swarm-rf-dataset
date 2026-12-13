"""Known-truth signals for the V1 checks (docs/validation/README.md)  (Member 1).

Used by tests/test_measure.py and scripts/check_find_band.py: a band signal with a known
place, on-time and strength is added to noise (fake or real), so what a measurement finds
can be compared with the truth.
"""
import numpy as np


def receiver_noise(n, fs, rng, edge_mhz=27.0, power=1.0):
    """Gaussian noise with a receiver-like spectrum: flat, rolling off past +-edge_mhz."""
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    f = np.abs(np.fft.fftfreq(n, 1 / fs)) / 1e6
    shape = np.where(f <= edge_mhz, 1.0, 10 ** (-(f - edge_mhz) * 0.6))
    y = np.fft.ifft(np.fft.fft(x) * np.sqrt(shape))
    return (y * np.sqrt(power / np.mean(np.abs(y) ** 2))).astype(np.complex64)


def burst_mask(n, fs, burst_ms=1.0, gap_ms=3.0, rng=None):
    """An activity mask: bursts of `burst_ms` with gaps around `gap_ms` (jittered +-30%)."""
    rng = rng if rng is not None else np.random.default_rng(0)
    mask = np.zeros(n, bool)
    t = int(gap_ms * 1e-3 * fs * rng.uniform(0.3, 1.0))
    while t < n:
        b = int(burst_ms * 1e-3 * fs)
        mask[t:t + b] = True
        t += b + int(gap_ms * 1e-3 * fs * rng.uniform(0.7, 1.3))
    return mask


def on_pattern(n, fs, on_frac, rng, mean_on_ms=1.0):
    """bool per sample: a switching pattern that is on `on_frac` of the time on average,
    with on runs of about `mean_on_ms` (exponential lengths)."""
    on = np.zeros(n, bool)
    if on_frac <= 0:
        return on
    if on_frac >= 1:
        on[:] = True
        return on
    mean_off = mean_on_ms * (1 - on_frac) / on_frac
    t, state = 0, bool(rng.random() < on_frac)
    while t < n:
        d = int(rng.exponential(mean_on_ms if state else mean_off) * 1e-3 * fs) + 1
        on[t:t + d] = state
        t += d
        state = not state
    return on


def band_signal(n, fs, low_mhz, high_mhz, level_db, noise_density, rng, profile=None):
    """Noise-like signal filling low..high MHz, its spectral density `level_db` above the
    noise's. `noise_density`: the noise's power per Hz (flat noise). With `profile`
    (f_mhz, density), the noise's density per frequency (e.g. from quiet_profile), the band
    follows that shape instead, so it is `level_db` above the noise at EVERY frequency."""
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    f = np.fft.fftfreq(n, 1 / fs) / 1e6
    keep = (f >= low_mhz) & (f < high_mhz)
    if profile is None:
        dens = np.full(keep.sum(), float(noise_density))
    else:
        pf, pd_ = profile
        order = np.argsort(pf)
        dens = np.interp(f[keep], np.asarray(pf)[order], np.asarray(pd_)[order])
    X = np.fft.fft(x)
    Y = np.zeros(n, complex)
    Y[keep] = X[keep] * np.sqrt(dens / dens.mean())
    y = np.fft.ifft(Y)
    width = (high_mhz - low_mhz) * 1e6
    want = float(dens.mean()) * 10 ** (level_db / 10) * width   # band power
    return (y * np.sqrt(want / np.mean(np.abs(y) ** 2))).astype(np.complex64)


def quiet_profile(x, mask, fs, nfft=4096):
    """The noise's power per Hz at each frequency (f_mhz, density), from the quiet stretches
    (mask off, as noise_model.quiet_segments), averaged over nfft-sample Hann-windowed pieces."""
    from ..noise_model import quiet_segments
    win = np.hanning(nfft)
    acc, cnt = np.zeros(nfft), 0
    for s, e in quiet_segments(mask, fs):
        L = ((e - s) // nfft) * nfft
        if L == 0:
            continue
        p = np.abs(np.fft.fft(np.asarray(x[s:s + L]).reshape(-1, nfft) * win, axis=1)) ** 2
        acc += p.sum(axis=0)
        cnt += p.shape[0]
    return np.fft.fftfreq(nfft, 1 / fs) / 1e6, acc / max(cnt, 1) / (fs * (win ** 2).sum())


def add_band(noise, fs, low_mhz, high_mhz, level_db, on_frac, rng, noise_density=None,
             mean_on_ms=1.0, profile=None):
    """noise + a switching band. Returns (signal, on per sample). `profile`: see band_signal.
    noise_density defaults to the noise's own average power per Hz inside the band."""
    n = len(noise)
    if noise_density is None:
        f = np.fft.fftfreq(n, 1 / fs) / 1e6
        inband = (f >= low_mhz) & (f < high_mhz)
        noise_density = float(np.mean(np.abs(np.fft.fft(noise)[inband]) ** 2)) / (n * fs)
    on = on_pattern(n, fs, on_frac, rng, mean_on_ms)
    band = band_signal(n, fs, low_mhz, high_mhz, level_db, noise_density, rng, profile)
    return (noise + band * on).astype(np.complex64), on


def hopping_packets(n, fs, rng, per_ms=0.5, len_ms=0.4, width_mhz=1.0, level_db=12.0,
                    noise_power=1.0, span_mhz=25.0):
    """Short narrow packets at random frequencies (another radio, Bluetooth-like):
    `per_ms` packets per ms on average, each `len_ms` long and `width_mhz` wide."""
    out = np.zeros(n, np.complex64)
    k = int(n / fs * 1e3 * per_ms)
    L = int(len_ms * 1e-3 * fs)
    t = np.arange(L) / fs
    for _ in range(k):
        s = int(rng.integers(0, max(1, n - L)))
        fc = rng.uniform(-span_mhz, span_mhz) * 1e6
        x = (rng.standard_normal(L) + 1j * rng.standard_normal(L)) / np.sqrt(2)
        h = np.fft.fftfreq(L, 1 / fs)
        x = np.fft.ifft(np.fft.fft(x) * (np.abs(h) <= width_mhz * 1e6 / 2))
        p = noise_power / fs * 10 ** (level_db / 10) * width_mhz * 1e6
        x = x * np.sqrt(p / np.mean(np.abs(x) ** 2)) * np.exp(2j * np.pi * fc * t)
        out[s:s + L] += x.astype(np.complex64)
    return out


def block_truth(on, starts, blk):
    """The true on/off of each judged block: on for more than half of the block."""
    return np.array([on[s:s + blk].mean() > 0.5 for s in starts])
