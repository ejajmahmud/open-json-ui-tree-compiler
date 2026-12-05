"""Compiler and validator for declarative Open-JSON-UI component trees."""
import html
import re
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urlparse


ALLOWED_COMPONENTS: FrozenSet[str] = frozenset({
    "Page",
    "Grid",
    "Row",
    "Column",
    "Card",
    "Text",
    "Heading",
    "Button",
    "Input",
    "Select",
    "Image",
    "Link",
    "Badge",
    "Table",
    "List",
    "Divider",
})

_DANGEROUS_KEYS: FrozenSet[str] = frozenset({"__proto__", "constructor", "prototype"})
_EVENT_HANDLER_RE = re.compile(r"^on[a-z]+$", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|svg|style)\b[^>]*>", re.IGNORECASE)
_BREAKPOINT_KEYS: Tuple[str, ...] = ("span", "xs", "sm", "md", "lg", "xl")


@dataclass
class CompileIssue:
    path: str
    code: str
    severity: str
    message: str


@dataclass
class CompiledNode:
    component_type: str
    props: Dict[str, Any] = field(default_factory=dict)
    children: List["CompiledNode"] = field(default_factory=list)


@dataclass
class CompileResult:
    valid: bool
    root: Optional[CompiledNode]
    node_count: int
    max_depth_seen: int
    aria_synthesized: List[str] = field(default_factory=list)
    sanitized_props: List[str] = field(default_factory=list)
    errors: List[CompileIssue] = field(default_factory=list)
    warnings: List[CompileIssue] = field(default_factory=list)


def _is_safe_url(url: str) -> Tuple[bool, str]:
    cleaned = re.sub(r"[\x00-\x20]+", "", url).lower()
    if cleaned.startswith(("javascript:", "vbscript:", "data:text/html", "data:application/javascript")):
        return False, "Blocked executable URI scheme"
    parsed = urlparse(url.strip())
    if parsed.scheme and parsed.scheme.lower() not in ("http", "https", "mailto", "tel", "data"):
        return False, f"Disallowed URI scheme {parsed.scheme!r}"
    if parsed.scheme.lower() == "data" and not cleaned.startswith("data:image/"):
        return False, "Only data:image/* URIs are allowed"
    return True, "ok"


def _sanitize_value(val: Any, path: str, sanitized_log: List[str]) -> Any:
    if isinstance(val, str):
        if _HTML_TAG_RE.search(val):
            sanitized_log.append(f"{path}:escaped_html")
            return html.escape(val, quote=True)
        return val
    if isinstance(val, list):
        return [_sanitize_value(item, f"{path}[{i}]", sanitized_log) for i, item in enumerate(val)]
    if isinstance(val, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in val.items():
            if not isinstance(k, str) or k in _DANGEROUS_KEYS or _EVENT_HANDLER_RE.match(k):
                sanitized_log.append(f"{path}.{k}:stripped_unsafe_key")
                continue
            cleaned[k] = _sanitize_value(v, f"{path}.{k}", sanitized_log)
        return cleaned
    return val


class OpenJsonUiCompiler:
    """Validates, sanitizes, and compiles Open-JSON-UI trees into normalized nodes."""

    def __init__(
        self,
        max_depth: int = 16,
        max_nodes: int = 1000,
        grid_columns: int = 12,
        allowed_components: FrozenSet[str] = ALLOWED_COMPONENTS,
    ) -> None:
        if max_depth <= 0 or max_nodes <= 0 or grid_columns <= 0:
            raise ValueError("max_depth, max_nodes, and grid_columns must be > 0")
        self.max_depth = max_depth
        self.max_nodes = max_nodes
        self.grid_columns = grid_columns
        self.allowed_components = allowed_components

    def compile(self, tree: Dict[str, Any]) -> CompileResult:
        errors: List[CompileIssue] = []
        warnings: List[CompileIssue] = []
        aria_synthesized: List[str] = []
        sanitized_props: List[str] = []
        state = {"count": 0, "max_depth": 0, "last_heading": 0}

        def walk(node: Any, path: str, depth: int) -> Optional[CompiledNode]:
            if not isinstance(node, dict):
                errors.append(CompileIssue(path, "INVALID_NODE", "error", "UI node must be a JSON object"))
                return None

            state["count"] += 1
            if state["count"] > self.max_nodes:
                errors.append(CompileIssue(path, "MAX_NODES_EXCEEDED", "error", f"Node count exceeds max_nodes={self.max_nodes}"))
                return None

            if depth > self.max_depth:
                errors.append(CompileIssue(path, "MAX_DEPTH_EXCEEDED", "error", f"Tree depth {depth} exceeds max_depth={self.max_depth}"))
                return None
            state["max_depth"] = max(state["max_depth"], depth)

            comp_type = node.get("type")
            if not isinstance(comp_type, str) or comp_type not in self.allowed_components:
                errors.append(CompileIssue(path, "UNKNOWN_COMPONENT", "error", f"Unsupported component type {comp_type!r}"))
                return None

            raw_props = node.get("props", {})
            if raw_props is None:
                raw_props = {}
            if not isinstance(raw_props, dict):
                errors.append(CompileIssue(path, "INVALID_PROPS", "error", "Node 'props' must be an object"))
                return None

            props: Dict[str, Any] = {}
            for pk, pv in raw_props.items():
                if not isinstance(pk, str):
                    continue
                if pk in _DANGEROUS_KEYS:
                    errors.append(CompileIssue(f"{path}.{pk}", "UNSAFE_PROP_KEY", "error", f"Forbidden prototype key {pk!r}"))
                    continue
                if _EVENT_HANDLER_RE.match(pk):
                    sanitized_props.append(f"{path}.props.{pk}:stripped_event_handler")
                    warnings.append(CompileIssue(f"{path}.props.{pk}", "STRIPPED_EVENT_HANDLER", "warning", f"Stripped inline event handler {pk!r}"))
                    continue
                props[pk] = _sanitize_value(pv, f"{path}.props.{pk}", sanitized_props)

            # URL sanitization for Link.href and Image.src
            for url_key in ("href", "src"):
                if url_key in props:
                    u_val = props[url_key]
                    if not isinstance(u_val, str) or not u_val.strip():
                        errors.append(CompileIssue(f"{path}.props.{url_key}", "INVALID_URL", "error", f"{comp_type}.{url_key} must be a non-empty string"))
                    else:
                        ok_url, url_msg = _is_safe_url(u_val)
                        if not ok_url:
                            errors.append(CompileIssue(f"{path}.props.{url_key}", "UNSAFE_URL_XSS", "error", f"{url_msg}: {u_val!r}"))

            # Responsive grid constraint validation
            if comp_type in ("Column", "Grid"):
                for bp in _BREAKPOINT_KEYS:
                    if bp in props:
                        span_val = props[bp]
                        if not isinstance(span_val, int) or isinstance(span_val, bool) or not (1 <= span_val <= self.grid_columns):
                            errors.append(CompileIssue(
                                f"{path}.props.{bp}",
                                "INVALID_GRID_SPAN",
                                "error",
                                f"Grid span '{bp}' must be integer 1..{self.grid_columns}, got {span_val!r}",
                            ))

            # Accessibility / ARIA checks and deterministic fallbacks
            if comp_type == "Heading":
                lvl = props.get("level", 2)
                if not isinstance(lvl, int) or isinstance(lvl, bool) or not (1 <= lvl <= 6):
                    errors.append(CompileIssue(f"{path}.props.level", "INVALID_HEADING_LEVEL", "error", "Heading level must be 1..6"))
                else:
                    if state["last_heading"] > 0 and lvl > state["last_heading"] + 1:
                        warnings.append(CompileIssue(
                            path,
                            "HEADING_LEVEL_SKIP",
                            "warning",
                            f"Heading jumped from h{state['last_heading']} to h{lvl}",
                        ))
                    state["last_heading"] = lvl
                props.setdefault("role", "heading")
                props.setdefault("aria-level", lvl if isinstance(lvl, int) else 2)

            elif comp_type == "Button":
                label = props.get("label") or props.get("text")
                aria_label = props.get("aria-label")
                if not aria_label:
                    fallback = str(label or props.get("icon") or props.get("action") or "Action button").strip()
                    props["aria-label"] = fallback
                    aria_synthesized.append(f"{path}:aria-label={fallback}")
                    if not label:
                        warnings.append(CompileIssue(path, "SYNTHESIZED_BUTTON_ARIA", "warning", f"Synthesized aria-label {fallback!r} for icon/action Button"))

            elif comp_type == "Image":
                if "alt" not in props or not isinstance(props.get("alt"), str):
                    fallback_alt = str(props.get("title") or "Decorative image")
                    props["alt"] = fallback_alt
                    aria_synthesized.append(f"{path}:alt={fallback_alt}")
                    warnings.append(CompileIssue(path, "SYNTHESIZED_IMAGE_ALT", "warning", "Image missing 'alt'; synthesized fallback alt text"))

            elif comp_type in ("Input", "Select"):
                if not props.get("aria-label") and not props.get("label"):
                    fallback_lbl = str(props.get("placeholder") or props.get("name") or comp_type).strip()
                    props["aria-label"] = fallback_lbl
                    aria_synthesized.append(f"{path}:aria-label={fallback_lbl}")
                    warnings.append(CompileIssue(path, "SYNTHESIZED_INPUT_ARIA", "warning", f"{comp_type} missing label; synthesized aria-label"))

            raw_children = node.get("children", [])
            if raw_children is None:
                raw_children = []
            if not isinstance(raw_children, list):
                errors.append(CompileIssue(path, "INVALID_CHILDREN", "error", "Node 'children' must be a list"))
                raw_children = []

            compiled_children: List[CompiledNode] = []
            row_span_sum = 0
            for idx, ch in enumerate(raw_children):
                cn = walk(ch, f"{path}.children[{idx}]", depth + 1)
                if cn is not None:
                    compiled_children.append(cn)
                    if comp_type == "Row" and cn.component_type == "Column":
                        row_span_sum += cn.props.get("span", self.grid_columns)

            if comp_type == "Row" and row_span_sum > self.grid_columns:
                warnings.append(CompileIssue(
                    path,
                    "ROW_GRID_OVERFLOW",
                    "warning",
                    f"Row column spans sum to {row_span_sum} > {self.grid_columns}; columns will wrap",
                ))

            return CompiledNode(component_type=comp_type, props=props, children=compiled_children)

        root_node = walk(tree, "root", 1)
        return CompileResult(
            valid=len(errors) == 0,
            root=root_node,
            node_count=state["count"],
            max_depth_seen=state["max_depth"],
            aria_synthesized=aria_synthesized,
            sanitized_props=sanitized_props,
            errors=errors,
            warnings=warnings,
        )
