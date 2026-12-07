"""Operators for the Cross-Domain Transform Bench.

Each operator is drawn from a goal design in the Drive goals audit register
(2026-12-06). Where a shipped system already implements the design, the
registry metadata says so honestly in the "wraps" field; the bench-side
operator implements the same method locally so chains can run end to end.
Standard library only.
"""

import colorsys
import cmath
import json
import math
import random

from .registry import Operator, Registry
from .state import State, state_hash


# --------------------------------------------------------------------------
# Shared math
# --------------------------------------------------------------------------

def _fft(values):
    """Iterative-free radix-2 FFT over a power-of-two length list."""
    n = len(values)
    if n == 1:
        return values
    even = _fft(values[0::2])
    odd = _fft(values[1::2])
    out = [0j] * n
    for k in range(n // 2):
        t = cmath.exp(-2j * math.pi * k / n) * odd[k]
        out[k] = even[k] + t
        out[k + n // 2] = even[k] - t
    return out


def _band_of(freq):
    if freq < 250.0:
        return "low"
    if freq <= 4000.0:
        return "mid"
    return "high"


# --------------------------------------------------------------------------
# Chain 1: spectrum to color to world (Sonimage, entry 22; Realms 4D, entry 25)
# --------------------------------------------------------------------------

def encode_wav_spectrum(state, params):
    """Encode raw audio samples into band energies (Sonimage front end)."""
    samples = state.data["samples"]
    sample_rate = state.data["sample_rate"]
    n = 1
    while n < len(samples):
        n *= 2
    padded = [complex(v, 0.0) for v in samples] + [0j] * (n - len(samples))
    spectrum = _fft(padded)
    bands = {"low": 0.0, "mid": 0.0, "high": 0.0}
    peak_freq = 0.0
    peak_mag = 0.0
    for k in range(n // 2):
        freq = k * sample_rate / n
        energy = abs(spectrum[k]) ** 2
        bands[_band_of(freq)] += energy
        if abs(spectrum[k]) > peak_mag:
            peak_mag = abs(spectrum[k])
            peak_freq = freq
    data = {
        "sample_rate": sample_rate,
        "bands": {k: round(v, 4) for k, v in bands.items()},
        "total_energy": round(sum(bands.values()), 4),
        "peak_freq": round(peak_freq, 3),
    }
    return State("spectrum", data)


def map_spectral_bands(state, params):
    """Sonimage mapping: high band to red, mid to green, low to blue."""
    bands = state.data["bands"]
    top = max(bands.values())
    if top <= 0.0:
        palette = {"r": 0, "g": 0, "b": 0}
    else:
        palette = {
            "r": int(round(255 * bands["high"] / top)),
            "g": int(round(255 * bands["mid"] / top)),
            "b": int(round(255 * bands["low"] / top)),
        }
    data = {"palette": palette, "total_energy": state.data["total_energy"]}
    return State("palette", data)


def _hex(rgb):
    return "#%02x%02x%02x" % (rgb[0], rgb[1], rgb[2])


def _scale(rgb, factor):
    return tuple(max(0, min(255, int(round(c * factor)))) for c in rgb)


def render_realms_world(state, params):
    """Render a palette into a layered world spec (Realms 4D contract).

    The world is three semantic layers (sky, mid-ground, foreground) in the
    manner of the layered world builders, delivered as one self-contained
    HTML file plus its JSON spec.
    """
    p = state.data["palette"]
    base = (p["r"], p["g"], p["b"])
    hue, _light, _sat = colorsys.rgb_to_hls(p["r"] / 255.0, p["g"] / 255.0, p["b"] / 255.0)
    world = {
        "layers": {
            "sky": _hex(_scale(base, 1.0)),
            "midground": _hex(_scale(base, 0.6)),
            "foreground": _hex(_scale(base, 0.3)),
        },
        "portal_hue_degrees": round(hue * 360.0, 2),
        "seed": params.get("seed", 1),
        "palette": p,
    }
    html = (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
        "<title>Realms World, Bench Render</title></head><body style=\"margin:0\">"
        "<div style=\"height:34vh;background:%s\"></div>"
        "<div style=\"height:33vh;background:%s\"></div>"
        "<div style=\"height:33vh;background:%s\"></div>"
        "</body></html>\n"
        % (world["layers"]["sky"], world["layers"]["midground"], world["layers"]["foreground"])
    )
    return State("world", world, artifact=html.encode("utf-8"),
                 meta={"artifact_ext": "html"})


def gate_palette_world(state, params, ctx):
    """Gate: world carries all three layers and the source energy was real."""
    min_energy = params.get("min_total_energy", 1.0)
    layers = state.data.get("layers", {})
    missing = [k for k in ("sky", "midground", "foreground") if k not in layers]
    energy = ctx["by_operator"]["wav_spectrum_encoder"]["data"]["total_energy"]
    if missing:
        return {"passed": False, "measurement": {"missing_layers": missing},
                "threshold": "layers sky, midground, foreground all present",
                "detail": "world is missing layers: %s" % ", ".join(missing)}
    passed = energy >= min_energy
    return {"passed": passed, "measurement": energy, "threshold": min_energy,
            "detail": "source spectrum total energy %s the threshold" %
                      ("met" if passed else "fell below")}


# --------------------------------------------------------------------------
# Chain 2: catalog to sampled composition to scene render
# (fine-tune pipeline, entry 8; sampling engine, entry 7; tuning, entries 6
# and 19; scene renderer contract, Open Music Creation System, entry 4)
# --------------------------------------------------------------------------

def encode_catalog(state, params):
    """Encode a catalog of tracks into a flat grain population."""
    population = []
    sections = {}
    for track in state.data["tracks"]:
        for section in track["sections"]:
            count = section["grains"]
            sections[section["name"]] = sections.get(section["name"], 0) + count
            for i in range(count):
                population.append({
                    "grain_id": "%s/%s/%d" % (track["title"], section["name"], i),
                    "track": track["title"],
                    "section": section["name"],
                    "midi": section["base_midi"] + (i % 12),
                })
    data = {"population": population, "sections": sections, "total": len(population)}
    return State("catalog", data)


def sample_stratified(state, params):
    """Stratified sampling: draw proportionally from each section.

    Every selection decision is recorded (grain ids in draw order), so the
    composition is explainable, per the sampling engine design.
    """
    count = params.get("count", 24)
    rng = random.Random(params.get("seed", 7))
    by_section = {}
    for grain in state.data["population"]:
        by_section.setdefault(grain["section"], []).append(grain)
    total = state.data["total"]
    draws = []
    plan = []
    assigned = 0
    names = sorted(by_section)
    for idx, name in enumerate(names):
        if idx == len(names) - 1:
            take = count - assigned
        else:
            take = int(round(count * len(by_section[name]) / total))
            assigned += take
        plan.append((name, take))
    for name, take in plan:
        pool = by_section[name]
        for _ in range(take):
            draws.append(rng.choice(pool))
    data = {"draws": draws, "count": len(draws),
            "section_plan": {name: take for name, take in plan}}
    return State("sample", data)


def map_temperament(state, params):
    """Interval and tuning engine: pitch steps to frequencies.

    f = 440 x 2^((m - 69) / division) with division 12 by default, the
    equal-temperament formula of the Theory Engine; other divisions give
    the microtonal tunings of the Marxophone design.
    """
    division = params.get("division", 12)
    events = []
    for grain in state.data["draws"]:
        m = grain["midi"]
        freq = 440.0 * (2.0 ** ((m - 69) / float(division)))
        events.append({"grain_id": grain["grain_id"], "track": grain["track"],
                       "section": grain["section"], "midi": m,
                       "freq": round(freq, 4)})
    return State("composition", {"events": events, "division": division})


def render_scene(state, params):
    """Render a composition into a Musical Scene (Open Music Creation System).

    The scene is the source of truth: structure, parts, and notes as data.
    Audio is one possible rendering of the scene; the scene JSON is the
    artifact this bench emits.
    """
    tracks = {}
    order = []
    for event in state.data["events"]:
        if event["section"] not in tracks:
            tracks[event["section"]] = []
            order.append(event["section"])
        notes = tracks[event["section"]]
        notes.append({"grain_id": event["grain_id"], "midi": event["midi"],
                      "freq": event["freq"], "start": round(len(notes) * 0.25, 3),
                      "dur": 0.25})
    scene = {
        "title": params.get("title", "Bench Composition Scene"),
        "tempo_bpm": 96,
        "contract": "Musical Scene as source of truth (Open Music Creation System)",
        "tracks": [{"section": name, "notes": tracks[name]} for name in order],
    }
    artifact = (json.dumps(scene, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return State("scene", scene, artifact=artifact, meta={"artifact_ext": "json"})


def gate_composition(state, params, ctx):
    """Gate: scene notes trace to catalog grains and hold section proportions."""
    tolerance = params.get("tolerance", 0.25)
    catalog = ctx["by_operator"]["catalog_encoder"]["data"]
    population_ids = {g["grain_id"] for g in catalog["population"]}
    total_grains = catalog["total"]
    note_counts = {}
    note_total = 0
    for track in state.data["tracks"]:
        for note in track["notes"]:
            if note["grain_id"] not in population_ids:
                return {"passed": False,
                        "measurement": {"untraced_grain": note["grain_id"]},
                        "threshold": "every scene note traces to a catalog grain",
                        "detail": "scene contains a note with no catalog source"}
            if note["freq"] <= 0:
                return {"passed": False,
                        "measurement": {"nonpositive_freq": note["freq"]},
                        "threshold": "all frequencies positive",
                        "detail": "scene contains a non-positive frequency"}
            note_counts[track["section"]] = note_counts.get(track["section"], 0) + 1
            note_total += 1
    worst = 0.0
    worst_section = None
    for section, grains in catalog["sections"].items():
        expected = grains / total_grains
        observed = note_counts.get(section, 0) / note_total if note_total else 0.0
        dev = abs(observed - expected)
        if dev > worst:
            worst = dev
            worst_section = section
    passed = worst <= tolerance
    return {"passed": passed,
            "measurement": {"max_proportion_deviation": round(worst, 4),
                            "section": worst_section},
            "threshold": tolerance,
            "detail": "largest section proportion deviation %s the tolerance" %
                      ("within" if passed else "exceeded")}


# --------------------------------------------------------------------------
# Chain 3: fact list to verified encyclopedia entry
# (Inverse Knowledge Search, entry 31; hash gate pattern, LTR stack, entry 12)
# --------------------------------------------------------------------------

CHAIN_KINDS = ["observation", "experimental_result", "hypothesis",
               "verification", "derived_principle"]


def encode_facts(state, params):
    """Encode a list of atomic facts into an indexed fact store.

    Each fact carries source, timestamp, confidence, and reproducibility
    metadata, per the Inverse Knowledge Search design.
    """
    facts = {}
    for fact in state.data["facts"]:
        facts[fact["id"]] = {
            "id": fact["id"], "claim": fact["claim"], "kind": fact["kind"],
            "source": fact["source"], "timestamp": fact["timestamp"],
            "confidence": fact["confidence"],
            "reproducible": bool(fact["reproducible"]),
            "links": list(fact.get("links", [])),
        }
    return State("fact_index", {"facts": facts, "count": len(facts)})


def link_fact_chains(state, params):
    """Transform: follow fact links into reasoning chains.

    A chain is complete only when it walks the five link kinds in order:
    observation, experimental result, hypothesis, verification, derived
    principle. Entries may be synthesized only from completed chains.
    """
    facts = state.data["facts"]
    complete = []

    def walk(fact_id, path, kind_idx):
        fact = facts.get(fact_id)
        if fact is None or fact["kind"] != CHAIN_KINDS[kind_idx]:
            return
        path = path + [fact_id]
        if kind_idx == len(CHAIN_KINDS) - 1:
            complete.append(path)
            return
        for nxt in fact["links"]:
            walk(nxt, path, kind_idx + 1)

    for fact_id, fact in facts.items():
        if fact["kind"] == CHAIN_KINDS[0]:
            walk(fact_id, [], 0)
    data = {"facts": facts, "chains": complete, "count": state.data["count"]}
    return State("fact_graph", data)


def render_encyclopedia(state, params):
    """Render an encyclopedia entry from completed chains only."""
    facts = state.data["facts"]
    paragraphs = []
    cited = []
    labels = {"observation": "Observation", "experimental_result": "Result",
              "hypothesis": "Hypothesis", "verification": "Verification",
              "derived_principle": "Principle"}
    for chain in state.data["chains"]:
        sentences = []
        for fact_id in chain:
            fact = facts[fact_id]
            sentences.append("%s: %s" % (labels[fact["kind"]], fact["claim"]))
            cited.append(fact_id)
        paragraphs.append(" ".join(sentences))
    title = params.get("title", "Synthesized Entry")
    entry = {"title": title, "text": "\n\n".join(paragraphs),
             "cited_fact_ids": cited,
             "complete_chains": len(state.data["chains"])}
    artifact = ("# %s\n\n%s\n" % (title, entry["text"])).encode("utf-8")
    return State("entry", entry, artifact=artifact, meta={"artifact_ext": "md"})


def gate_hash_chain(state, params, ctx):
    """Gate: the verification layer for synthesized entries.

    Verifies (1) the provenance hash of the fact graph state matches the
    hash recorded at the transform stage boundary, and (2) every cited
    fact sits in a completed chain with confidence at or above the
    threshold and reproducibility on record. Unsupported claims fail.
    """
    min_confidence = params.get("min_confidence", 0.8)
    graph_snapshot = ctx["by_operator"]["fact_chain_linker"]
    recorded = ctx["op_hashes"]["fact_chain_linker"]["output"]
    recomputed = state_hash(graph_snapshot["kind"], graph_snapshot["data"])
    if recomputed != recorded:
        return {"passed": False,
                "measurement": {"provenance_hash": "mismatch",
                                "recorded": recorded, "recomputed": recomputed},
                "threshold": "stage hash equality",
                "detail": "fact graph state does not match its stage boundary hash"}
    graph = graph_snapshot["data"]
    facts = graph["facts"]
    in_chain = set()
    for chain in graph["chains"]:
        in_chain.update(chain)
    cited = state.data["cited_fact_ids"]
    if not cited:
        return {"passed": False, "measurement": {"cited_facts": 0},
                "threshold": "at least one completed chain cited",
                "detail": "entry cites no facts from any completed chain"}
    worst = None
    for fact_id in cited:
        fact = facts.get(fact_id)
        if fact is None or fact_id not in in_chain:
            return {"passed": False,
                    "measurement": {"unsupported_fact": fact_id},
                    "threshold": "every cited fact in a completed chain",
                    "detail": "entry cites a fact outside every completed chain"}
        if not fact["reproducible"]:
            return {"passed": False,
                    "measurement": {"unreproducible_fact": fact_id},
                    "threshold": "cited facts reproducible",
                    "detail": "entry cites a fact with no reproducibility on record"}
        if worst is None or fact["confidence"] < worst:
            worst = fact["confidence"]
    passed = worst >= min_confidence
    return {"passed": passed,
            "measurement": {"min_cited_confidence": worst},
            "threshold": min_confidence,
            "detail": "weakest cited fact confidence %s the threshold" %
                      ("met" if passed else "fell below")}


# --------------------------------------------------------------------------
# Registered operators not used by the first three chains
# (chaotic modulator, entry 14; growth recursion, entry 35)
# --------------------------------------------------------------------------

def modulate_chaotic(state, params):
    """Polished Raw: Rossler attractor modulation of a numeric series.

    Rossler system with a = 0.2, b = 0.2, c = 5.7, integration step 0.01;
    the normalized y component scales each value, deterministic in its
    stability, unpredictable in its texture.
    """
    values = state.data["values"]
    a, b, c = 0.2, 0.2, 5.7
    dt = params.get("dt", 0.01)
    depth = params.get("depth", 0.5)
    x, y, z = 0.1, 0.0, 0.0
    ys = []
    for _ in values:
        dx = -y - z
        dy = x + a * y
        dz = b + z * (x - c)
        x += dx * dt
        y += dy * dt
        z += dz * dt
        ys.append(y)
    peak = max((abs(v) for v in ys), default=0.0) or 1.0
    out = [round(v * (1.0 + depth * (ys[i] / peak)), 6)
           for i, v in enumerate(values)]
    return State("series", {"values": out})


def grow_mycelium(state, params):
    """Procedural mycelium: recursive hypha growth into a node and edge graph.

    Each tip spawns one to three branches at a random angle and distance
    with a random depth offset, recursion depth limited, seeded so a run
    is reproducible.
    """
    rng = random.Random(state.data.get("seed", 42))
    max_depth = state.data.get("max_depth", 4)
    nodes = [{"id": 0, "pos": [0.0, 0.0, 0.0], "depth": 0}]
    edges = []
    next_id = [1]

    def branch(parent_id, pos, depth):
        if depth >= max_depth:
            return
        for _ in range(rng.randint(1, 3)):
            angle = rng.uniform(0.0, 2.0 * math.pi)
            dist = rng.uniform(0.5, 1.5)
            dz = rng.uniform(-0.5, 0.5)
            new_pos = [round(pos[0] + dist * math.cos(angle), 4),
                       round(pos[1] + dist * math.sin(angle), 4),
                       round(pos[2] + dz, 4)]
            nid = next_id[0]
            next_id[0] += 1
            nodes.append({"id": nid, "pos": new_pos, "depth": depth + 1})
            edges.append([parent_id, nid])
            branch(nid, new_pos, depth + 1)

    branch(0, [0.0, 0.0, 0.0], 0)
    return State("graph", {"nodes": nodes, "edges": edges})


# --------------------------------------------------------------------------
# Registry seeding
# --------------------------------------------------------------------------

def build_registry():
    reg = Registry()
    reg.register(Operator(
        "wav_spectrum_encoder", "encode", "audio", "spectrum",
        encode_wav_spectrum, "Register entry 22 (Sonimage)",
        "FFT band energies (low, mid, high) of raw audio samples."))
    reg.register(Operator(
        "spectral_band_mapper", "transform", "spectrum", "palette",
        map_spectral_bands, "Register entry 22 (Sonimage)",
        "High band to red, mid to green, low to blue, normalized to the strongest band."))
    reg.register(Operator(
        "realms_world_renderer", "render", "palette", "world",
        render_realms_world, "Register entry 25 (Realms 4D)",
        "Layered world spec (sky, mid-ground, foreground) plus a single-file HTML render.",
        wraps="Design contract only; the full Realms 4D engine is a separate source document."))
    reg.register(Operator(
        "palette_world_gate", "gate", "world", "verdict",
        gate_palette_world, "Register entry 25 (Realms 4D), gate pattern from entry 12",
        "Requires all three world layers and source spectrum energy at or above threshold."))
    reg.register(Operator(
        "catalog_encoder", "encode", "catalog_json", "catalog",
        encode_catalog, "Register entry 8 (Artist Catalog Fine-Tune Pipeline)",
        "Flattens a track catalog into a grain population with section labels."))
    reg.register(Operator(
        "stratified_sampler", "transform", "catalog", "sample",
        sample_stratified, "Register entry 7 (Statistical Sampling Composition Engine)",
        "Stratified sampling across sections with every draw recorded for explainability.",
        wraps="Statistical Catalog Sampler and Studio v1.1.0 (shipped); same sampling method."))
    reg.register(Operator(
        "temperament_mapper", "transform", "sample", "composition",
        map_temperament, "Register entries 6 and 19 (Theory Engine, Marxophone)",
        "Pitch steps to frequencies by f = 440 x 2^((m - 69) / division).",
        wraps="VariTheory / Theory Engine Studio (shipped as VariTheory V18); same formula."))
    reg.register(Operator(
        "scene_renderer", "render", "composition", "scene",
        render_scene, "Register entry 4 (Open Music Creation System)",
        "Renders a composition into a Musical Scene, the source-of-truth document.",
        wraps="Scene contract from the Open Music Creation System build manual; that system itself is unbuilt."))
    reg.register(Operator(
        "composition_gate", "gate", "scene", "verdict",
        gate_composition, "Register entry 7, gate pattern from entry 12",
        "Every scene note traces to a catalog grain; section proportions hold within tolerance."))
    reg.register(Operator(
        "fact_encoder", "encode", "fact_list", "fact_index",
        encode_facts, "Register entry 31 (Inverse Knowledge Search)",
        "Indexes atomic facts with source, timestamp, confidence, reproducibility."))
    reg.register(Operator(
        "fact_chain_linker", "transform", "fact_index", "fact_graph",
        link_fact_chains, "Register entry 31 (Inverse Knowledge Search)",
        "Follows fact links into reasoning chains; a chain completes only with all five link kinds in order."))
    reg.register(Operator(
        "encyclopedia_renderer", "render", "fact_graph", "entry",
        render_encyclopedia, "Register entry 31 (Inverse Knowledge Search)",
        "Synthesizes an encyclopedia entry from completed chains only."))
    reg.register(Operator(
        "hash_chain_gate", "gate", "entry", "verdict",
        gate_hash_chain, "Register entry 12 (LTR Gatekeeper Stack)",
        "Verifies the fact graph stage hash and that every cited fact is in a completed, reproducible chain at or above the confidence threshold.",
        wraps="Provenance Ledger v1.0.0 (shipped) proves the hash-anchor half of this pattern."))
    reg.register(Operator(
        "chaotic_modulator", "transform", "series", "series",
        modulate_chaotic, "Register entry 14 (Polished Raw Chaotic DSP Module)",
        "Rossler attractor (a = 0.2, b = 0.2, c = 5.7, step 0.01) y component as modulation."))
    reg.register(Operator(
        "mycelium_growth", "transform", "growth_seed", "graph",
        grow_mycelium, "Register entry 35 (Procedural Mycelium Network Simulation)",
        "Recursive hypha branching, one to three branches per tip, depth limited, seeded."))
    return reg
