"""Open-JSON-UI Tree Compiler: depth caps, responsive grid checks, ARIA fallbacks, XSS guard."""
from .core import (
    ALLOWED_COMPONENTS,
    CompileIssue,
    CompileResult,
    CompiledNode,
    OpenJsonUiCompiler,
)

__version__ = "0.1.0"
__all__ = [
    "ALLOWED_COMPONENTS",
    "CompileIssue",
    "CompileResult",
    "CompiledNode",
    "OpenJsonUiCompiler",
]
