"""Distance -> loss  (owner: Member 3, Abdelhamid). Layer B1.

msg_snr_db is the SNR (over the receiver noise, Phase A P1) of a REFERENCE drone at 3-D distance
cfg.ref_distance_m and altitude cfg.ref_altitude_m. A message from a drone at distance d and
altitude h gets
    SNR = msg_snr_db - (PL(d, h) - PL(ref_distance_m, ref_altitude_m))
so only path-loss DIFFERENCES are used: transmit power, antenna gains and the receiver noise
are the same for every message and cancel.

Models (d = 3-D distance in m, fc in Hz, h = drone altitude in m):
  free_space   Friis: 20 log10(4 pi d fc / c)
  two_ray      direct + flat-ground reflection, Fresnel coefficient (vertical polarisation,
               ITU-R P.527-6 eq. 91 / Maeng et al. 2023), medium dry ground of ITU-R P.2040-4,
               isotropic antennas
  tr36777_rma  3GPP TR 36.777 Table B-2, RMa-AV LOS: max(23.9 - 1.8 log10 h, 20) log10 d
               + 20 log10(40 pi fc_GHz / 3)
  tr36777_uma  3GPP TR 36.777 Table B-2, UMa-AV LOS: 28.0 + 22 log10 d + 20 log10 fc_GHz
Large-scale mean loss only: shadowing is B2, fading B3, echoes B4.

Validation: docs/validation/B1_distance.md.
"""
import numpy as np

C = 299_792_458.0
PATHLOSS_MODELS = ("off", "free_space", "two_ray", "tr36777_rma", "tr36777_uma")


def ground_medium_dry(fc_hz):
    """(relative permittivity, conductivity S/m) of medium dry ground, ITU-R P.2040-4 Table 3:
    eps_r = 15 f^-0.1, sigma = 0.035 f^1.63, f in GHz, valid 1-10 GHz. At 2.4375 GHz: 13.72, 0.150."""
    f = fc_hz / 1e9
    if not 1.0 <= f <= 10.0:
        raise ValueError("ITU-R P.2040 ground values are given for 1-10 GHz only")
    return 15.0 * f ** -0.1, 0.035 * f ** 1.63


GROUND_EPS_R, GROUND_SIGMA_S_M = ground_medium_dry(2.4375e9)   # two_ray ground (our carrier)


def free_space_db(d_m, fc_hz):
    return 20 * np.log10(4 * np.pi * np.asarray(d_m, float) * fc_hz / C)


def fresnel_vertical(psi, fc_hz, eps_r=GROUND_EPS_R, sigma=GROUND_SIGMA_S_M):
    """Reflection coefficient of flat ground, vertical polarisation, grazing angle psi (rad)
    (ITU-R P.527-6 eq. 91 with theta = 90 deg - psi). Gamma -> -1 at grazing incidence.
    Complex permittivity eps_r - j 17.98 sigma / f_GHz (ITU-R P.2040) = eps_r - j 60 sigma lambda."""
    eps_c = eps_r - 1j * 60.0 * sigma * C / fc_hz
    s, root = np.sin(psi), np.sqrt(eps_c - np.cos(psi) ** 2)
    return (eps_c * s - root) / (eps_c * s + root)


def two_ray_db(d_m, fc_hz, h_tx_m, h_rx_m, eps_r=GROUND_EPS_R, sigma=GROUND_SIGMA_S_M):
    d = np.asarray(d_m, float)
    dz = h_tx_m - h_rx_m
    r = np.sqrt(np.maximum(d ** 2 - dz ** 2, 0.0))            # horizontal distance
    d_ref = np.sqrt(r ** 2 + (h_tx_m + h_rx_m) ** 2)            # path via the ground
    psi = np.arctan2(h_tx_m + h_rx_m, r)
    gamma = fresnel_vertical(psi, fc_hz, eps_r, sigma)
    k = 2 * np.pi * fc_hz / C
    field = 1 + gamma * (d / d_ref) * np.exp(-1j * k * (d_ref - d))
    return free_space_db(d, fc_hz) - 20 * np.log10(np.maximum(np.abs(field), 1e-6))


def path_loss_db(d_m, fc_hz, model, h_tx_m=None, h_rx_m=None):
    """Path loss in dB at 3-D distance d_m (m) and carrier fc_hz. h_tx_m = drone altitude,
    h_rx_m = ground receiver height (needed by two_ray and tr36777_rma)."""
    d = np.asarray(d_m, float)
    if np.any(d <= 0):
        raise ValueError("distance must be > 0")
    f_ghz = fc_hz / 1e9
    if model == "free_space":
        out = free_space_db(d, fc_hz)
    elif model == "two_ray":
        out = two_ray_db(d, fc_hz, _need(h_tx_m), _need(h_rx_m))
    elif model == "tr36777_rma":
        n10 = max(23.9 - 1.8 * np.log10(_need(h_tx_m)), 20.0)
        out = n10 * np.log10(d) + 20 * np.log10(40 * np.pi * f_ghz / 3)
    elif model == "tr36777_uma":
        out = 28.0 + 22 * np.log10(d) + 20 * np.log10(f_ghz)
    else:
        raise ValueError(f"unknown path-loss model {model!r}")
    return float(out) if np.ndim(out) == 0 else out


def _need(h):
    if h is None:
        raise ValueError("this path-loss model needs the antenna heights")
    return float(h)


def snr_offset_db(d_m, cfg, h_tx_m=None):
    """SNR change vs the reference drone: -(PL(d, h) - PL(ref)). 0 when the layer is off."""
    if cfg.distance_model == "off":
        return 0.0
    h = cfg.ref_altitude_m if h_tx_m is None else h_tx_m
    pl = path_loss_db(d_m, cfg.fc_hz, cfg.distance_model, h, cfg.rx_height_m)
    pl_ref = path_loss_db(cfg.ref_distance_m, cfg.fc_hz, cfg.distance_model,
                          cfg.ref_altitude_m, cfg.rx_height_m)
    return -(pl - pl_ref)
