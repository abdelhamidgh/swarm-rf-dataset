"""Level 1 - receiver noise  (Member 1).

Real receivers add noise to every sample they hear, whether or not anything is
transmitting. Level 0 leaves the quiet parts at exact zero; this stage adds noise
to the whole stream, so those parts are no longer silent.

The strength is set from the MESSAGE power: the signal-to-noise ratio (SNR) is
`cfg.msg_power` over the added noise power, in dB. Message power does not depend
on the recording, so the same SNR means the same thing for every pair.

`noise_type`:
    "none"  no added noise (Level 0, the default)
    "awgn"  white Gaussian noise: the textbook reference
    "fitted" noise that copies the spectrum, I/Q imbalance and power wobble of the
             quiet parts of our real recordings (noise_model.py; the model file is
             made by scripts/fit_noise_model.py and named in cfg.noise_model_path)
"""
import numpy as np

NOISE_TYPES = ("none", "awgn", "fitted")


def noise_power(snr_db, ref_power):
    """Total noise power (I and Q together) that gives `snr_db` against `ref_power`."""
    return ref_power / 10.0 ** (snr_db / 10.0)


def awgn(n, power, rng):
    """`n` complex white Gaussian noise samples with total power `power`.

    I and Q are independent and each carries half the power. Float32 keeps the
    memory small (a 5 ms example at 60 MS/s is 300,000 samples)."""
    scale = np.float32(np.sqrt(power / 2.0))
    out = np.empty(n, dtype=np.complex64)
    out.real = rng.standard_normal(n, dtype=np.float32) * scale
    out.imag = rng.standard_normal(n, dtype=np.float32) * scale
    return out


def add_noise(iq, snr_db, rng, ref_power=1.0, model=None):
    """Return `iq` plus noise at `snr_db` below `ref_power` (complex64).

    iq         one example (1-D complex array); it is not changed in place.
    snr_db     message power over noise power, in dB.
    rng        a numpy Generator; the same seed gives the same noise.
    ref_power  the reference (message) power, normally `cfg.msg_power`.
    model      None for white noise. Otherwise an object with
               `generate(n, power, rng)` that returns `n` complex noise samples
               of total power `power` (for example noise_model.FittedNoise). If it
               also has `finish(iq, power)`, the noisy example is passed through it
               (FittedNoise rounds it onto the receiver's converter grid).
    """
    iq = np.asarray(iq)
    power = noise_power(snr_db, ref_power)
    if model is None:
        noise = awgn(len(iq), power, rng)
    else:
        noise = np.asarray(model.generate(len(iq), power, rng))
        if noise.shape != iq.shape:
            raise ValueError(f"noise model returned shape {noise.shape}, expected {iq.shape}")
        if hasattr(model, "finish"):           # e.g. round onto the receiver's converter grid
            return np.asarray(model.finish(iq + noise, power)).astype(np.complex64)
    return (iq + noise).astype(np.complex64)
