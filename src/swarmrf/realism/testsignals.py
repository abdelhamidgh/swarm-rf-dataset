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


# ---------------------------------------------------------------------------
# receiver flaws with known values (V1 for measure_receiver_flaws; also for the receiver step)
# ---------------------------------------------------------------------------
def apply_iq_imbalance(x, q_gain, iq_phase_deg):
    """The I/Q imbalance convention of the measurement files: I stays, Q becomes
    q_gain * (Q cos(phi) + I sin(phi)), phi = iq_phase_deg."""
    phi = np.radians(iq_phase_deg)
    i, q = x.real, x.imag
    return (i + 1j * q_gain * (q * np.cos(phi) + i * np.sin(phi))).astype(np.complex64)


def apply_mirror_profile(x, fs, rho_of_abs_mhz):
    """A mirror that depends on frequency: Y(f) = X(f) + rho(|f|) conj(X(-f)), rho a function
    of |f| in MHz (complex). measure_receiver_flaws reads rho back per band of frequency."""
    n = len(x)
    X = np.fft.fft(x)
    f = np.fft.fftfreq(n, 1 / fs) / 1e6
    mirror = np.conj(X[(-np.arange(n)) % n])
    return np.fft.ifft(X + rho_of_abs_mhz(np.abs(f)) * mirror).astype(np.complex64)


def apply_filter(x, fs, f_mhz, gain_db):
    """The receiver's band-edge shape: gain_db (power, dB) at f_mhz, in between linear, applied
    in frequency."""
    n = len(x)
    f = np.fft.fftfreq(n, 1 / fs) / 1e6
    g = np.interp(f, f_mhz, gain_db)
    return np.fft.ifft(np.fft.fft(x) * 10 ** (g / 20)).astype(np.complex64)


def random_bursts(n, fs, mask, low_mhz, high_mhz, level_db, rng, noise_power=1.0):
    """A random-looking (circular, like an OFDM link) signal filling low..high MHz where `mask`
    is on, its power per Hz `level_db` above that of noise of `noise_power` spread over fs."""
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    f = np.fft.fftfreq(n, 1 / fs) / 1e6
    keep = (f >= low_mhz) & (f < high_mhz)
    y = np.fft.ifft(np.fft.fft(x) * keep)
    want = noise_power / fs * 10 ** (level_db / 10) * (high_mhz - low_mhz) * 1e6
    y *= np.sqrt(want / np.mean(np.abs(y) ** 2))
    return (y * mask).astype(np.complex64)


def burst_wave(n, fs, centre_mhz, width_mhz, level_db, noise_density, rng):
    """One burst of another radio: noise-like and flat over centre +- width/2 (Wi-Fi's OFDM and
    Bluetooth's narrow FSK both look like this at our resolution), its power per Hz `level_db`
    above the noise's (`noise_density`, power per Hz)."""
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    f = np.fft.fftfreq(n, 1 / fs)
    keep = np.abs(f - centre_mhz * 1e6) <= width_mhz * 1e6 / 2
    y = np.fft.ifft(np.fft.fft(x) * keep)
    want = noise_density * 10 ** (level_db / 10) * width_mhz * 1e6
    return (y * np.sqrt(want / max(np.mean(np.abs(y) ** 2), 1e-30))).astype(np.complex64)


def planted_bursts(n, fs, rng, kinds=("wifi", "bt"), per_s=200.0, levels_db=(3.0, 30.0),
                   noise_power=1.0, edge_mhz=24.0, min_gap_us=20.0, dc_db=None):
    """Receiver-like noise with other radios' bursts at known places. Returns (signal, truth):
    truth = list of dicts start_s, end_s, centre_mhz, bandwidth_mhz, level_db, kind. Bursts do
    not overlap each other in time (at least `min_gap_us` apart), so each one can be judged.
      "wifi": 16.6 MHz wide (20 MHz OFDM's occupied band), 28 us - 2 ms (a short acknowledgement), centre one of
              -15 / -10 / -5 / 0 / +5 / +10 / +15 MHz (2.4 GHz channels seen from 2437.5 MHz)
      "bt":   1 MHz wide, 80 - 400 us, centre anywhere (hopping)
    dc_db: also the receiver's DC offset wandering at this level (dc_wobble), not a burst."""
    noise = receiver_noise(n, fs, rng, power=noise_power)
    f = np.fft.fftfreq(n, 1 / fs)
    flat = np.abs(f) < 20e6                      # the noise's own power per Hz where it is flat
    dens = float(np.mean(np.abs(np.fft.fft(noise)[flat]) ** 2) / (n * fs))
    out, truth = noise.copy(), []
    t = int(rng.exponential(fs / per_s))
    gap = int(min_gap_us * 1e-6 * fs)
    while True:
        kind = kinds[int(rng.integers(len(kinds)))]
        if kind == "wifi":
            dur, width = rng.uniform(28e-6, 2e-3), 16.6
            centre = float(rng.choice([-15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0]))
        else:
            dur, width = rng.uniform(80e-6, 400e-6), 1.0
            centre = float(rng.uniform(-edge_mhz, edge_mhz))
        L = int(dur * fs)
        if t + L >= n:
            break
        lvl = float(rng.uniform(*levels_db))
        out[t:t + L] += burst_wave(L, fs, centre, width, lvl, dens, rng)
        truth.append({"start_s": t / fs, "end_s": (t + L) / fs, "centre_mhz": centre,
                      "bandwidth_mhz": width, "level_db": lvl, "kind": kind})
        t += L + gap + int(rng.exponential(fs / per_s))
    if dc_db is not None:
        out += dc_wobble(n, fs, rng, level_db=dc_db, noise_density=dens)
    return out.astype(np.complex64), truth


def dc_wobble(n, fs, rng, level_db=5.0, width_mhz=0.5, on_frac=0.5, mean_on_ms=0.3, noise_density=None):
    """The receiver's DC offset wandering: noise-like, `width_mhz` wide around 0 Hz, `level_db`
    over the noise's power per Hz, switching on and off (on `on_frac` of the time, runs of about
    `mean_on_ms`): what the real recordings show around 0 Hz in their quiet time."""
    dens = noise_density if noise_density is not None else 1.0 / fs
    on = on_pattern(n, fs, on_frac, rng, mean_on_ms)
    return (burst_wave(n, fs, 0.0, width_mhz, level_db, dens, rng) * on).astype(np.complex64)


def band_times_of(on, fs, low_mhz, high_mhz, checked=None):
    """A realism.overlap.BandTimes for a known switching band: its on runs (bool per sample) at
    low..high MHz, all of the recording checked unless `checked` (bool per sample) is given."""
    from .overlap import BandTimes

    def runs(flags):
        d = np.diff(np.concatenate(([0], flags.astype(np.int8), [0])))
        return np.flatnonzero(d == 1), np.flatnonzero(d == -1)

    s, e = runs(np.asarray(on, bool))
    rows = [(a, b, low_mhz, high_mhz) for a, b in zip(s, e)]
    cs, ce = runs(np.ones(len(on), bool) if checked is None else np.asarray(checked, bool))
    return BandTimes(rows, list(zip(cs, ce)))
