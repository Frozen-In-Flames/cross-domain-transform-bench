"""Cross-Domain Transform Bench.

One local workbench implementing the four-part shape found across the
Drive goals register:

    output = Gate( Render( Transform( Encode( input ) ) ) )
"""

from .operators import build_registry
from .registry import Operator, Registry
from .runner import ChainError, Runner, verify_proof_sheet
from .state import State, state_hash

__all__ = ["State", "state_hash", "Operator", "Registry", "build_registry",
           "Runner", "ChainError", "verify_proof_sheet"]
