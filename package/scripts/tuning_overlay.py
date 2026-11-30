"""Overlay of the auto-tuned pacing values (Florence 2026-11-23).

pam_state.sh forces cloud/state/inputs/ to equal origin/main, so a cloud sandbox cannot push edits to pam_params.csv.
The tuner therefore writes cloud/state/tuning/active.json (cloud/state/** is pushable) and every reader of
pam_params.csv applies it on top: only the four tuned keys, nothing else can be overridden from there.
"""
import json
import os

TUNED = ("pipeline_leads", "active_leads", "scan_calls_per_turn", "scan_batch_gap_s")


def active_path(params_path):
    return os.path.join(os.path.dirname(os.path.abspath(params_path)), "..", "tuning", "active.json")


def read_active(params_path):
    try:
        with open(active_path(params_path)) as fh:
            doc = json.load(fh)
        return {k: doc[k] for k in TUNED if k in doc}
    except (OSError, ValueError):
        return {}


def apply(params, params_path, as_text=False):
    """Mutate and return params; csv readers hold strings (as_text=True), scan_slice holds numbers."""
    for key, value in read_active(params_path).items():
        params[key] = str(value) if as_text else value
    return params
