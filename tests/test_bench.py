"""End-to-end tests for the Cross-Domain Transform Bench.

Run from the project root:  python -m unittest discover -s tests -v
"""

import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bench import (ChainError, Runner, State, build_registry, state_hash,
                   verify_proof_sheet)
from bench.chains import (CHAIN_CATALOG_SCENE, CHAIN_FACT_ENTRY,
                          CHAIN_SPECTRUM_WORLD, catalog_input, facts_input,
                          tone_mixture_input)
from bench.operators import gate_hash_chain


class BenchTestCase(unittest.TestCase):
    def setUp(self):
        self.registry = build_registry()
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "provenance.jsonl")
        self.runner = Runner(self.registry, log_path=self.log)


class TestRegistry(BenchTestCase):
    def test_registry_seeded_from_register(self):
        names = set(self.registry.names())
        expected = {"wav_spectrum_encoder", "spectral_band_mapper",
                    "realms_world_renderer", "catalog_encoder",
                    "stratified_sampler", "temperament_mapper",
                    "scene_renderer", "fact_encoder", "fact_chain_linker",
                    "encyclopedia_renderer", "hash_chain_gate",
                    "chaotic_modulator", "mycelium_growth"}
        self.assertTrue(expected.issubset(names),
                        "missing operators: %s" % (expected - names))
        for name in names:
            op = self.registry.get(name)
            self.assertIn(op.stage, ("encode", "transform", "render", "gate"))
            self.assertTrue(op.source.startswith("Register entr"))


class TestChain1(BenchTestCase):
    def test_spectrum_to_color_to_world_end_to_end(self):
        sheet = self.runner.run(CHAIN_SPECTRUM_WORLD, tone_mixture_input(),
                                self.tmp)
        self.assertEqual(sheet["status"], "completed")
        self.assertTrue(sheet["proof"]["gate"]["passed"])
        # The 6000 Hz tone is the strongest, so red (high band) saturates.
        palette = sheet["snapshots"]["transform"]["data"]["palette"]
        self.assertEqual(palette["r"], 255)
        self.assertGreater(palette["g"], palette["b"])
        world = sheet["snapshots"]["render"]["data"]
        self.assertEqual(set(world["layers"]),
                         {"sky", "midground", "foreground"})
        self.assertTrue(os.path.exists(
            os.path.join(self.tmp,
                         os.path.basename(os.path.dirname(
                             sheet["proof_sheet_file"])),
                         sheet["output"]["artifact_file"])))
        self.assertTrue(verify_proof_sheet(sheet))
        # Provenance log recorded one line per executed stage, gate included.
        with open(self.log) as fh:
            lines = fh.read().strip().split("\n")
        self.assertEqual(len(lines), 4)

    def test_silence_fails_the_gate(self):
        silent = State("audio", {"sample_rate": 16000,
                                 "samples": [0.0] * 8000})
        sheet = self.runner.run(CHAIN_SPECTRUM_WORLD, silent, self.tmp)
        self.assertEqual(sheet["status"], "rejected")
        gate = sheet["proof"]["gate"]
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["stage"], "gate")
        self.assertIn("measurement", gate)
        self.assertIn("threshold", gate)
        self.assertIsNone(sheet["output"])


class TestChain2(BenchTestCase):
    def test_catalog_to_composition_to_scene_end_to_end(self):
        sheet = self.runner.run(CHAIN_CATALOG_SCENE, catalog_input(), self.tmp)
        self.assertEqual(sheet["status"], "completed")
        scene = sheet["snapshots"]["render"]["data"]
        notes = [n for t in scene["tracks"] for n in t["notes"]]
        self.assertEqual(len(notes), 24)
        self.assertTrue(all(n["freq"] > 0 for n in notes))
        # A4 (midi 69) is not necessarily drawn, but the temperament formula
        # is exact: check one known mapping from the composition snapshot.
        events = sheet["snapshots"]["transform_2"]["data"]["events"]
        for e in events:
            self.assertAlmostEqual(e["freq"],
                                   440.0 * 2 ** ((e["midi"] - 69) / 12.0),
                                   places=3)
        gate = sheet["proof"]["gate"]
        self.assertEqual(gate["measurement"]["max_proportion_deviation"], 0.0)
        self.assertTrue(verify_proof_sheet(sheet))

    def test_sampling_is_deterministic(self):
        a = self.runner.run(CHAIN_CATALOG_SCENE, catalog_input(), self.tmp)
        runner2 = Runner(self.registry,
                         log_path=os.path.join(self.tmp, "log2.jsonl"))
        b = runner2.run(CHAIN_CATALOG_SCENE, catalog_input(), self.tmp)
        self.assertEqual(a["proof"]["stage_hashes"],
                         b["proof"]["stage_hashes"])


class TestChain3(BenchTestCase):
    def test_fact_list_to_verified_entry_end_to_end(self):
        sheet = self.runner.run(CHAIN_FACT_ENTRY, facts_input(), self.tmp)
        self.assertEqual(sheet["status"], "completed")
        entry = sheet["snapshots"]["render"]["data"]
        # Only the complete chain (f1..f5) may be cited; the g chain has
        # no verification link and must never reach the entry.
        self.assertEqual(entry["cited_fact_ids"],
                         ["f1", "f2", "f3", "f4", "f5"])
        self.assertEqual(entry["complete_chains"], 1)
        gate = sheet["proof"]["gate"]
        self.assertEqual(gate["measurement"]["min_cited_confidence"], 0.88)
        self.assertTrue(verify_proof_sheet(sheet))

    def test_missing_verification_link_rejects_the_run(self):
        data = facts_input().data
        broken = copy.deepcopy(data)
        for fact in broken["facts"]:
            if fact["id"] == "f3":
                fact["links"] = []  # hypothesis no longer reaches verification
        sheet = self.runner.run(CHAIN_FACT_ENTRY, State("fact_list", broken),
                                self.tmp)
        self.assertEqual(sheet["status"], "rejected")
        gate = sheet["proof"]["gate"]
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["measurement"]["cited_facts"], 0)
        self.assertIsNone(sheet["output"])

    def test_low_confidence_fact_rejects_the_run(self):
        data = facts_input().data
        weak = copy.deepcopy(data)
        for fact in weak["facts"]:
            if fact["id"] == "f4":
                fact["confidence"] = 0.5
        sheet = self.runner.run(CHAIN_FACT_ENTRY, State("fact_list", weak),
                                self.tmp)
        self.assertEqual(sheet["status"], "rejected")
        self.assertEqual(
            sheet["proof"]["gate"]["measurement"]["min_cited_confidence"], 0.5)


class TestNegativeControls(BenchTestCase):
    def test_gate_rejects_an_unsupported_cited_fact(self):
        """Negative control: an entry citing a fact outside every completed
        chain must be rejected by the gate itself."""
        sheet = self.runner.run(CHAIN_FACT_ENTRY, facts_input(), self.tmp)
        graph = sheet["snapshots"]["transform"]
        tampered_entry = State("entry", {
            "title": "Forged Entry",
            "text": "Principle: step size must stay at or below 0.01.",
            "cited_fact_ids": ["f1", "g5"],  # g5 sits in no completed chain
            "complete_chains": 1,
        })
        ctx = {"by_operator": {"fact_chain_linker": graph},
               "op_hashes": {"fact_chain_linker":
                             {"output": state_hash(graph["kind"],
                                                   graph["data"])}}}
        verdict = gate_hash_chain(tampered_entry, {"min_confidence": 0.8}, ctx)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["measurement"]["unsupported_fact"], "g5")

    def test_tampered_proof_sheet_fails_verification(self):
        """Negative control: mutating a recorded stage state after the run
        breaks the stage hash, and verification must catch it."""
        sheet = self.runner.run(CHAIN_FACT_ENTRY, facts_input(), self.tmp)
        self.assertTrue(verify_proof_sheet(sheet))
        forged = copy.deepcopy(sheet)
        forged["snapshots"]["transform"]["data"]["facts"]["f1"]["confidence"] = 0.1
        self.assertFalse(verify_proof_sheet(forged))

    def test_type_mismatch_is_a_chain_error(self):
        bad_spec = copy.deepcopy(CHAIN_FACT_ENTRY)
        bad_spec["transform"] = [{"op": "spectral_band_mapper"}]
        with self.assertRaises(ChainError):
            self.runner.run(bad_spec, facts_input(), self.tmp)


class TestRegisteredOperators(BenchTestCase):
    def test_chaotic_modulator_is_deterministic_and_bounded(self):
        op = self.registry.get("chaotic_modulator")
        src = State("series", {"values": [1.0] * 64})
        a = op.func(src, {})
        b = op.func(State("series", {"values": [1.0] * 64}), {})
        self.assertEqual(a.data, b.data)
        self.assertTrue(all(0.4 < v < 1.6 for v in a.data["values"]))
        self.assertTrue(any(abs(v - 1.0) > 0.01 for v in a.data["values"]))

    def test_mycelium_growth_is_seeded_and_depth_limited(self):
        op = self.registry.get("mycelium_growth")
        a = op.func(State("growth_seed", {"seed": 42, "max_depth": 3}), {})
        b = op.func(State("growth_seed", {"seed": 42, "max_depth": 3}), {})
        self.assertEqual(a.data, b.data)
        self.assertGreater(len(a.data["nodes"]), 1)
        self.assertTrue(all(n["depth"] <= 3 for n in a.data["nodes"]))
        self.assertEqual(len(a.data["edges"]), len(a.data["nodes"]) - 1)


if __name__ == "__main__":
    unittest.main()
