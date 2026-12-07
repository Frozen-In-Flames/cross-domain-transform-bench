"""Typed state passed between stages of the Cross-Domain Transform Bench.

Every stage boundary is hashed with SHA-256 over a canonical JSON form of
(kind, data), so any later mutation of a recorded state is detectable.
"""

import hashlib
import json


def canonical_bytes(kind, data):
    payload = {"kind": kind, "data": data}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return text.encode("utf-8")


def state_hash(kind, data):
    return hashlib.sha256(canonical_bytes(kind, data)).hexdigest()


class State:
    """A typed value flowing through a chain.

    kind:     type tag declared by operators (for example "spectrum").
    data:     JSON-serializable payload.
    artifact: optional rendered bytes produced by a render-stage operator.
    meta:     free-form operator notes (not part of the boundary hash).
    """

    def __init__(self, kind, data, artifact=None, meta=None):
        self.kind = kind
        self.data = data
        self.artifact = artifact
        self.meta = meta or {}

    def hash(self):
        return state_hash(self.kind, self.data)

    def snapshot(self):
        return {"kind": self.kind, "data": self.data}

    def __repr__(self):
        return "State(kind=%r, hash=%s)" % (self.kind, self.hash()[:12])
