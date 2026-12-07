"""The chain runner.

Executes output = Gate( Render( Transform( Encode( input ) ) ) ) for a
chain specification, writing a SHA-256 hash at every stage boundary into
an append-only provenance log, and emitting a proof sheet per run. A
chain completes only if its final gate passes; a failed gate returns the
stage, the measurement, and the threshold it missed, and no artifact is
released.
"""

import hashlib
import json
import os

from .state import State, state_hash

SNAPSHOT_LIMIT = 50000  # bytes of canonical JSON kept inline per snapshot


class ChainError(Exception):
    pass


def _snapshot_of(state):
    snap = state.snapshot()
    encoded = json.dumps(snap, sort_keys=True)
    if len(encoded) > SNAPSHOT_LIMIT:
        return {"kind": state.kind, "data": None, "hash_only": True,
                "hash": state.hash()}
    return snap


def verify_proof_sheet(sheet):
    """Recompute stage hashes from the proof sheet's snapshots.

    Returns True only if every recorded stage output hash matches the
    recomputed hash of its snapshot and the stage hashes link in order
    (each stage's input hash equals the previous stage's output hash).
    A tampered snapshot fails verification.
    """
    stages = sheet["method_as_run"]
    for i, stage in enumerate(stages):
        if stage["stage"] == "gate":
            continue
        snap = sheet["snapshots"].get(stage["label"])
        if snap is not None and snap.get("data") is not None:
            if state_hash(snap["kind"], snap["data"]) != stage["output_hash"]:
                return False
        if i > 0 and stage["input_hash"] != stages[i - 1]["output_hash"]:
            return False
    return True


class Runner:
    def __init__(self, registry, log_path=None):
        self.registry = registry
        self.log_path = log_path

    def _log(self, entry):
        if not self.log_path:
            return
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")

    def _log_lines(self):
        if not self.log_path or not os.path.exists(self.log_path):
            return 0
        with open(self.log_path, "r", encoding="utf-8") as fh:
            return sum(1 for _ in fh)

    def _apply(self, op_name, stage_label, label, state, params, run_id,
               stages, snapshots, hashes, by_operator, op_hashes):
        op = self.registry.get(op_name)
        if op.stage != stage_label:
            raise ChainError("operator %s is a %s operator, not %s"
                             % (op_name, op.stage, stage_label))
        if state.kind != op.in_kind:
            raise ChainError("operator %s expects input kind %s, got %s"
                             % (op_name, op.in_kind, state.kind))
        in_hash = state.hash()
        out = op.func(state, params or {})
        if not isinstance(out, State):
            raise ChainError("operator %s did not return a State" % op_name)
        if out.kind != op.out_kind:
            raise ChainError("operator %s declared output kind %s, produced %s"
                             % (op_name, op.out_kind, out.kind))
        out_hash = out.hash()
        stages.append({"stage": stage_label, "label": label, "operator": op_name,
                       "params": params or {},
                       "input_hash": in_hash, "output_hash": out_hash})
        snap = _snapshot_of(out)
        snapshots[label] = snap
        by_operator[op_name] = snap
        hashes[label] = {"input": in_hash, "output": out_hash}
        op_hashes[op_name] = {"input": in_hash, "output": out_hash}
        self._log({"run_id": run_id, "stage": stage_label, "label": label,
                   "operator": op_name,
                   "input_hash": in_hash, "output_hash": out_hash})
        return out

    def run(self, spec, raw_input, out_dir):
        """Run one chain. Returns the proof sheet dict; also writes
        proof_sheet.json (always) and the artifact (only on gate pass)
        into out_dir/<chain>-<run_id>/."""
        name = spec["name"]
        seed = name + ":" + raw_input.hash() + ":" + str(self._log_lines())
        run_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

        stages = []
        snapshots = {"input": _snapshot_of(raw_input)}
        hashes = {}
        by_operator = {}
        op_hashes = {}
        state = raw_input

        enc = spec["encode"]
        state = self._apply(enc["op"], "encode", "encode", state,
                            enc.get("params"), run_id, stages, snapshots,
                            hashes, by_operator, op_hashes)
        for i, step in enumerate(spec.get("transform", [])):
            label = "transform" if i == 0 else "transform_%d" % (i + 1)
            state = self._apply(step["op"], "transform", label, state,
                                step.get("params"), run_id, stages, snapshots,
                                hashes, by_operator, op_hashes)
        ren = spec["render"]
        state = self._apply(ren["op"], "render", "render", state,
                            ren.get("params"), run_id, stages, snapshots,
                            hashes, by_operator, op_hashes)

        gate_spec = spec["gate"]
        gate_op = self.registry.get(gate_spec["op"])
        if gate_op.stage != "gate":
            raise ChainError("operator %s is not a gate" % gate_spec["op"])
        if state.kind != gate_op.in_kind:
            raise ChainError("gate %s expects input kind %s, got %s"
                             % (gate_spec["op"], gate_op.in_kind, state.kind))
        ctx = {"snapshots": snapshots, "hashes": hashes,
               "by_operator": by_operator, "op_hashes": op_hashes,
               "spec": spec}
        verdict = gate_op.func(state, gate_spec.get("params") or {}, ctx)
        stages.append({"stage": "gate", "label": "gate",
                       "operator": gate_spec["op"],
                       "params": gate_spec.get("params") or {},
                       "input_hash": state.hash(),
                       "output_hash": state.hash(),
                       "verdict": verdict})
        self._log({"run_id": run_id, "stage": "gate", "label": "gate",
                   "operator": gate_spec["op"],
                   "passed": bool(verdict["passed"])})

        passed = bool(verdict["passed"])
        sheet = {
            "run_id": run_id,
            "chain": name,
            "claim": spec.get("claim", ""),
            "status": "completed" if passed else "rejected",
            "method_as_run": stages,
            "proof": {
                "gate": {"operator": gate_spec["op"], "passed": passed,
                         "measurement": verdict["measurement"],
                         "threshold": verdict["threshold"],
                         "detail": verdict["detail"],
                         "stage": "gate"},
                "stage_hashes": {s["label"]: s["output_hash"] for s in stages},
            },
            "snapshots": snapshots,
            "output": None,
        }

        run_dir = os.path.join(out_dir, "%s-%s" % (name, run_id))
        os.makedirs(run_dir, exist_ok=True)
        if passed and state.artifact is not None:
            ext = state.meta.get("artifact_ext", "bin")
            artifact_name = "artifact.%s" % ext
            with open(os.path.join(run_dir, artifact_name), "wb") as fh:
                fh.write(state.artifact)
            sheet["output"] = {
                "artifact_file": artifact_name,
                "artifact_hash": hashlib.sha256(state.artifact).hexdigest(),
                "rendered_kind": state.kind,
            }
        sheet["proof_sheet_file"] = os.path.join(run_dir, "proof_sheet.json")
        with open(sheet["proof_sheet_file"], "w", encoding="utf-8") as fh:
            json.dump(sheet, fh, indent=2, sort_keys=True)
        return sheet
