"""CLI for Open-JSON-UI Tree Compiler."""
import argparse
import json
from typing import List, Optional
from .core import OpenJsonUiCompiler

_DEMO_TREE = {
    "type": "Page",
    "props": {"title": "Agent Status"},
    "children": [
        {"type": "Heading", "props": {"level": 1, "text": "System Overview"}},
        {
            "type": "Row",
            "children": [
                {
                    "type": "Column",
                    "props": {"span": 6, "md": 6},
                    "children": [{"type": "Button", "props": {"icon": "play", "action": "start"}}],
                },
                {
                    "type": "Column",
                    "props": {"span": 6, "md": 6},
                    "children": [{"type": "Link", "props": {"href": "https://example.com/docs", "text": "Docs"}}],
                },
            ],
        },
    ],
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compile and validate Open-JSON-UI component trees")
    parser.add_argument("--tree-file", help="Path to JSON UI tree file")
    parser.add_argument("--max-depth", type=int, default=16, help="Maximum component nesting depth")
    args = parser.parse_args(argv)

    if args.tree_file:
        with open(args.tree_file, "r", encoding="utf-8") as fh:
            tree = json.load(fh)
    else:
        tree = _DEMO_TREE

    res = OpenJsonUiCompiler(max_depth=args.max_depth).compile(tree)
    print(json.dumps({
        "valid": res.valid,
        "nodeCount": res.node_count,
        "maxDepth": res.max_depth_seen,
        "ariaSynthesized": res.aria_synthesized,
        "sanitizedProps": res.sanitized_props,
        "errors": [{"path": e.path, "code": e.code, "message": e.message} for e in res.errors],
        "warnings": [{"path": w.path, "code": w.code, "message": w.message} for w in res.warnings],
    }, indent=2))
    return 0 if res.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
