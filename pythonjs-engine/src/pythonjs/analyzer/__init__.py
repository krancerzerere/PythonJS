"""Semantic analysis, scope management, and name resolution for PythonJS."""

from .scope import Binding, Scope, ScopeKind
from .semantic import SemanticAnalyzer, SemanticError, SemanticResult

__all__ = [
    "Binding",
    "Scope",
    "ScopeKind",
    "SemanticAnalyzer",
    "SemanticError",
    "SemanticResult",
]
