"""The operator registry.

Each operator declares its stage (encode, transform, render, or gate), its
input and output state kinds, the register entry it is drawn from, and its
method. Gate operators return a verdict dict instead of a State:
{"passed": bool, "measurement": ..., "threshold": ..., "detail": str}.
"""


class Operator:
    def __init__(self, name, stage, in_kind, out_kind, func, source, description, wraps=None):
        if stage not in ("encode", "transform", "render", "gate"):
            raise ValueError("unknown stage: %r" % stage)
        self.name = name
        self.stage = stage
        self.in_kind = in_kind
        self.out_kind = out_kind
        self.func = func
        self.source = source
        self.description = description
        self.wraps = wraps

    def describe(self):
        d = {
            "name": self.name,
            "stage": self.stage,
            "in_kind": self.in_kind,
            "out_kind": self.out_kind,
            "source": self.source,
            "description": self.description,
        }
        if self.wraps:
            d["wraps"] = self.wraps
        return d


class Registry:
    def __init__(self):
        self._ops = {}

    def register(self, op):
        if op.name in self._ops:
            raise ValueError("operator already registered: %s" % op.name)
        self._ops[op.name] = op
        return op

    def get(self, name):
        if name not in self._ops:
            raise KeyError("no operator named %r in the registry" % name)
        return self._ops[name]

    def names(self):
        return sorted(self._ops)

    def describe_all(self):
        return [self._ops[n].describe() for n in self.names()]
