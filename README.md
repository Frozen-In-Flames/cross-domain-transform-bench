# Cross-Domain Transform Bench

A local workbench that implements the four-part shape found across the
Drive goals register (audit of 2026-12-06):

    output = Gate( Render( Transform( Encode( input ) ) ) )

The 38 goals in that register stop being 38 separate documents and become
operators in a single registry. A chain runs one encoder, one or more
transform operators, one renderer, and one gate. A SHA-256 hash of the
state is written at every stage boundary into an append-only provenance
log. A chain completes only if its final gate passes, and every run
emits a proof sheet: the claim, the method as actually run, and the
proof. Standard library only; nothing to install.

## Claims

### Claim 1: The four-stage pattern runs as a composable system

As stated: any source artifact plus a chain specification in JSON naming
one encoder, one or more operators, one renderer, and one gate produces
a rendered artifact and its own evidence at the same time.

As implemented: chain specifications are Python dicts in exactly that
JSON shape (bench/chains.py), executed by bench/runner.py against the
operator registry in bench/operators.py. Each operator declares its
stage, its input and output state kinds, the register entry it is drawn
from, and its method. The runner enforces the declared kinds at every
stage and refuses a mismatched chain.

Method: bench/state.py (typed states, canonical hashing), bench/
registry.py (operator declarations), bench/operators.py (the seeded
operators), bench/runner.py (execution, provenance log, proof sheets).

Proof: the three chains of section 5 of the audit were run end to end on
2026-12-06 and all completed; see Proofs below. Test suite: 13 tests,
13 passed.

### Claim 2: Every stage boundary is hash-anchored and auditable

As stated: at every stage boundary the bench writes a SHA-256 hash of
the state into an append-only provenance log, using the gatekeeper
pattern from the LTR stack (register entry 12), so any output can be
replayed and audited stage by stage.

As implemented: the hash covers the canonical JSON of (kind, data) for
the state leaving each stage. Each proof sheet records the input and
output hash of every stage, the stage snapshots, and the gate verdict.
bench.runner.verify_proof_sheet recomputes every stage hash from the
snapshots and checks the linkage; the bench CLI exposes it as
`python -m bench.cli verify <proof_sheet.json>`.

Proof: the demonstration runs below carry linked hashes (each stage's
input hash equals the previous stage's output hash), the copied sample
proof sheet at examples/sample_proof_sheet.json verifies, and a
negative-control test mutates a recorded stage state and shows
verification failing.

### Claim 3: A chain completes only if its gate passes

As stated: a failed gate returns the stage, the measurement, and the
threshold it missed, never a bare error, and no artifact is released.

As implemented: gate operators return a verdict dict (passed,
measurement, threshold, detail). On failure the runner writes the proof
sheet with status "rejected" and the full verdict, and writes no
artifact file.

Proof: three rejection tests pass (silence at the world gate, a fact
chain missing its verification link, a cited fact below the confidence
threshold), plus a direct negative control in which an entry citing a
fact outside every completed chain is rejected by the gate itself.

## Implications

The audit's proof tally followed the formula exactly: the proven goals
in the register are the ones whose gate exists and has been run. The
Bench is the instrument that runs gates. Each new operator added to the
registry converts one more register design from a document into a
runnable stage, and each new chain produces new work and its evidence in
the same run. The unique value is not any single operator; it is that
provenance is structural here. An output of the Bench cannot exist
without the hashes and measurements that vouch for it.

## Methods

### The registry

Fifteen operators are seeded, each drawn from a register entry:

| Operator | Stage | Source design |
|---|---|---|
| wav_spectrum_encoder | encode | Sonimage (entry 22) |
| spectral_band_mapper | transform | Sonimage (entry 22) |
| realms_world_renderer | render | Realms 4D (entry 25) |
| palette_world_gate | gate | Realms 4D with the LTR gate pattern (entries 25, 12) |
| catalog_encoder | encode | Artist Catalog Fine-Tune Pipeline (entry 8) |
| stratified_sampler | transform | Statistical Sampling Composition Engine (entry 7) |
| temperament_mapper | transform | Theory Engine and Marxophone (entries 6, 19) |
| scene_renderer | render | Open Music Creation System (entry 4) |
| composition_gate | gate | Sampling engine with the LTR gate pattern (entries 7, 12) |
| fact_encoder | encode | Inverse Knowledge Search (entry 31) |
| fact_chain_linker | transform | Inverse Knowledge Search (entry 31) |
| encyclopedia_renderer | render | Inverse Knowledge Search (entry 31) |
| hash_chain_gate | gate | LTR Gatekeeper Stack (entry 12) |
| chaotic_modulator | transform | Polished Raw Chaotic DSP Module (entry 14) |
| mycelium_growth | transform | Procedural Mycelium Network Simulation (entry 35) |

Where a shipped system already implements the design, the registry says
so in its wraps field rather than claiming the Bench built it: the
stratified sampler names the shipped Statistical Catalog Sampler and
Studio v1.1.0, the temperament mapper names VariTheory V18, and the hash
chain gate names Provenance Ledger v1.0.0 as proof of the hash-anchor
half of its pattern. The scene renderer wraps only the scene contract of
the Open Music Creation System; that system itself remains unbuilt, and
the registry entry says so.

### The three chains

1. **spectrum-to-color-to-world.** Encode: FFT band energies of a
   three-tone mixture (110 Hz at 0.3, 880 Hz at 0.5, 6000 Hz at 0.9, half
   a second at 16 kHz). Transform: Sonimage band mapping, high to red,
   mid to green, low to blue. Render: a three-layer world spec with a
   single-file HTML artifact. Gate: all three layers present and source
   spectrum energy at or above 1,000,000.
2. **catalog-to-composition-to-scene.** Encode: a two-track catalog
   (examples/catalog.json) flattened to 96 grains across Verse, Chorus,
   and Bridge sections. Transform: stratified sampling of 24 grains
   (seed 7, every draw recorded), then the temperament mapper,
   f = 440 x 2^((m - 69) / 12). Render: a Musical Scene JSON with one
   track per section. Gate: every note traces to a catalog grain and
   section proportions hold within 0.25.
3. **fact-list-to-verified-entry.** Encode: nine atomic facts indexed
   with source, timestamp, confidence, and reproducibility. Transform:
   link following into reasoning chains; a chain completes only with all
   five link kinds in order (observation, experimental result,
   hypothesis, verification, derived principle). Render: an encyclopedia
   entry synthesized from completed chains only. Gate: the fact graph
   stage hash must match its boundary hash, and every cited fact must
   sit in a completed, reproducible chain at confidence 0.8 or above.

### Running it

    python -m bench.cli list
    python -m bench.cli run-all
    python -m bench.cli run fact-list-to-verified-entry
    python -m bench.cli verify runs/<run-dir>/proof_sheet.json
    python -m unittest discover -s tests

Runs land in runs/<chain>-<run_id>/ with proof_sheet.json and, on gate
pass, the artifact. The provenance log is runs/provenance.jsonl.

## Proofs

Demonstration runs, 2026-12-06, all three chains completed:

- spectrum-to-color-to-world: palette (r 255, g 79, b 28), exactly the
  Sonimage mapping of the input tones (the 6000 Hz tone dominates, so
  red saturates). World layers: sky #ff4f1c, midground #992f11,
  foreground #4c1808. Gate measurement: total spectrum energy
  18,841,600.52 against a threshold of 1,000,000.
- catalog-to-composition-to-scene: 24 notes rendered into a scene of
  three tracks (Verse 12, Chorus 8, Bridge 4). Gate measurement:
  maximum section proportion deviation 0.0 against a tolerance of 0.25.
  Two runs with the same seed produce identical stage hashes.
- fact-list-to-verified-entry: the entry cites exactly the five facts of
  the one completed chain (f1 to f5); the second chain in the input,
  which skips its verification link, contributes nothing. Gate
  measurement: minimum cited confidence 0.88 against a threshold of 0.8.
  The proof sheet verifies under `bench.cli verify`.

Test suite: 13 tests, 13 passed, covering the registry seeding, all
three chains end to end, determinism of sampling, and the registered
chaotic modulator and growth recursion. Negative controls, all passing:
silence rejected at the world gate; a fact chain missing its
verification link rejected with zero cited facts; a cited fact at
confidence 0.5 rejected against the 0.8 threshold; an entry citing a
fact outside every completed chain rejected by the gate directly; a
proof sheet with a mutated stage snapshot fails verification; a chain
spec with a type-mismatched operator raises a chain error before
running.

## UNPROVEN

- The remaining register designs are not yet operators. Fifteen
  operators are seeded from six register designs plus two gates; the
  other register entries (entries 1 to 3, 5, 9 to 11, 13, 15 to 18, 20,
  21, 23, 24, 26 to 30, 32 to 34, 36 to 38) have no Bench operator yet.
- The Realms world render is a layered color spec with a static HTML
  preview. It is not the Realms 4D engine (no 4D folding, portals, or
  possession controller), and it does not claim to be.
- The Musical Scene is rendered as JSON only. No audio rendering of a
  scene exists in the Bench; in the Open Music Creation System design,
  audio is one rendering of the scene, and that rendering step is
  UNPROVEN here.
- The encyclopedia entry is synthesized from the nine-fact example set.
  Behavior on a large fact store, including chain search performance, is
  UNPROVEN.
- The provenance log is a local append-only file. Tamper evidence rests
  on the stage hashes inside each proof sheet; the log itself has no
  external anchoring.
- Nothing in this repository has been published or pushed anywhere. It
  is a local build.
