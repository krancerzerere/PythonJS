"""Static scope tree and binding definitions for JavaScript analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, List, Optional

from ..lexer.tokens import SourceLocation


class ScopeKind(Enum):
    GLOBAL = auto()
    MODULE = auto()
    FUNCTION = auto()
    BLOCK = auto()
    CATCH = auto()
    CLASS = auto()


@dataclass
class Binding:
    """Represents a statically declared binding in a lexical or variable scope."""

    name: str
    kind: str  # "var", "let", "const", "function", "class", "param", "import", "catch"
    location: Optional[SourceLocation]
    is_mutable: bool = True
    is_hoisted: bool = False
    is_tdz: bool = False
    referenced: bool = False


@dataclass
class Scope:
    """Static scope node used during semantic analysis and name resolution."""

    kind: ScopeKind
    parent: Optional[Scope] = None
    bindings: Dict[str, Binding] = field(default_factory=dict)
    children: List[Scope] = field(default_factory=list)

    def nearest_var_scope(self) -> Scope:
        """Return the nearest enclosing function, module, or global scope for `var` hoisting."""
        cur: Optional[Scope] = self
        while cur is not None:
            if cur.kind in (ScopeKind.FUNCTION, ScopeKind.MODULE, ScopeKind.GLOBAL):
                return cur
            cur = cur.parent
        return self

    def resolve(self, name: str) -> Optional[Binding]:
        """Resolve a variable name along the static lexical scope chain."""
        cur: Optional[Scope] = self
        while cur is not None:
            if name in cur.bindings:
                binding = cur.bindings[name]
                binding.referenced = True
                return binding
            cur = cur.parent
        return None
