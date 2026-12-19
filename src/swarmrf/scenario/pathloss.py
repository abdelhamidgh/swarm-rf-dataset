"""Distance -> loss  (owner: Member 3, Abdelhamid). Layer B1.

msg_snr_db is the SNR at cfg.ref_distance_m. A message from a drone at distance d gets
    SNR(d) = msg_snr_db - (PL(d) - PL(ref_distance_m))
Models: "free_space", "two_ray", "tr38901_rma" / "tr38901_uma" (3GPP TR 38.901 LOS).

Validation: docs/validation/B1_distance.md (V1 formula values; power vs distance slope inside
the AERPAW air-to-ground path-loss confidence interval; "off" must fail).
"""
from ..realism._todo import not_built

PATHLOSS_MODELS = ("off", "free_space", "two_ray", "tr38901_rma", "tr38901_uma")


def path_loss_db(d_m, fc_hz, model, h_tx_m=None, h_rx_m=None):
    """Path loss in dB at distance d_m (metres) and carrier fc_hz."""
    not_built(f"path_loss_db(model={model!r})", "Member 3")


def snr_offset_db(d_m, cfg):
    """SNR change vs the reference distance: -(PL(d) - PL(ref)). 0 when the layer is off."""
    if cfg.distance_model == "off":
        return 0.0
    return -(path_loss_db(d_m, cfg.fc_hz, cfg.distance_model)
             - path_loss_db(cfg.ref_distance_m, cfg.fc_hz, cfg.distance_model))
