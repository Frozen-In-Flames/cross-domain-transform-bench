"""The first three chains, exactly as specified in the evolution section
of the Drive goals audit (2026-12-06, section 5):

1. spectrum to color to world (Sonimage feeding Realms 4D)
2. catalog to sampled composition to scene render (the fine-tune
   pipeline, the sampling engine, and the Open Music Creation System)
3. fact list to verified encyclopedia entry (the Inverse Knowledge
   Search, with the hash gate as its verification layer)
"""

import json
import math
import os

from .state import State

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "examples")


def tone_mixture_input():
    """Synthetic three-tone audio: one tone per Sonimage band.

    110 Hz (low, amplitude 0.3), 880 Hz (mid, amplitude 0.5),
    6000 Hz (high, amplitude 0.9), half a second at 16 kHz.
    """
    sample_rate = 16000
    duration = 0.5
    tones = [(110.0, 0.3), (880.0, 0.5), (6000.0, 0.9)]
    samples = []
    for i in range(int(sample_rate * duration)):
        t = i / sample_rate
        samples.append(round(sum(a * math.sin(2.0 * math.pi * f * t)
                                 for f, a in tones), 6))
    return State("audio", {"sample_rate": sample_rate, "samples": samples})


def catalog_input():
    with open(os.path.join(EXAMPLES_DIR, "catalog.json"),
              encoding="utf-8") as fh:
        return State("catalog_json", json.load(fh))


def facts_input(path=None):
    with open(path or os.path.join(EXAMPLES_DIR, "facts.json"),
              encoding="utf-8") as fh:
        return State("fact_list", json.load(fh))


CHAIN_SPECTRUM_WORLD = {
    "name": "spectrum-to-color-to-world",
    "claim": "An image (here, a layered world) painted by the spectrum of a sound.",
    "encode": {"op": "wav_spectrum_encoder"},
    "transform": [{"op": "spectral_band_mapper"}],
    "render": {"op": "realms_world_renderer", "params": {"seed": 1}},
    "gate": {"op": "palette_world_gate",
             "params": {"min_total_energy": 1000000.0}},
}

CHAIN_CATALOG_SCENE = {
    "name": "catalog-to-composition-to-scene",
    "claim": "A catalog becomes a sampled composition becomes a Musical Scene.",
    "encode": {"op": "catalog_encoder"},
    "transform": [
        {"op": "stratified_sampler", "params": {"count": 24, "seed": 7}},
        {"op": "temperament_mapper", "params": {"division": 12}},
    ],
    "render": {"op": "scene_renderer",
               "params": {"title": "Bench Composition Scene"}},
    "gate": {"op": "composition_gate", "params": {"tolerance": 0.25}},
}

CHAIN_FACT_ENTRY = {
    "name": "fact-list-to-verified-entry",
    "claim": "An encyclopedia entry synthesized only from verified chains of facts.",
    "encode": {"op": "fact_encoder"},
    "transform": [{"op": "fact_chain_linker"}],
    "render": {"op": "encyclopedia_renderer",
               "params": {"title": "Rossler Modulation, Verified Entry"}},
    "gate": {"op": "hash_chain_gate", "params": {"min_confidence": 0.8}},
}

CHAINS = {
    CHAIN_SPECTRUM_WORLD["name"]: (CHAIN_SPECTRUM_WORLD, tone_mixture_input),
    CHAIN_CATALOG_SCENE["name"]: (CHAIN_CATALOG_SCENE, catalog_input),
    CHAIN_FACT_ENTRY["name"]: (CHAIN_FACT_ENTRY, facts_input),
}
