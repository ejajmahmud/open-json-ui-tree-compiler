import contextlib
import io
import json
import os
import tempfile
import unittest
from open_json_ui_tree_compiler import OpenJsonUiCompiler
from open_json_ui_tree_compiler.cli import main


class TestOpenJsonUiTreeCompiler(unittest.TestCase):
    def test_valid_tree_and_aria_fallback_synthesis(self):
        tree = {
            "type": "Page",
            "children": [
                {"type": "Heading", "props": {"level": 1, "text": "Home"}},
                {"type": "Button", "props": {"icon": "refresh"}},
                {"type": "Image", "props": {"src": "https://example.com/logo.png"}},
            ],
        }
        res = OpenJsonUiCompiler().compile(tree)
        self.assertTrue(res.valid)
        self.assertEqual(res.node_count, 4)
        self.assertEqual(len(res.aria_synthesized), 2)
        btn = res.root.children[1]
        self.assertEqual(btn.props["aria-label"], "refresh")
        img = res.root.children[2]
        self.assertEqual(img.props["alt"], "Decorative image")

    def test_blocks_xss_urls_and_strips_event_handlers_and_script_tags(self):
        tree = {
            "type": "Card",
            "props": {"onclick": "alert(1)", "title": "<script>alert(1)</script>"},
            "children": [
                {"type": "Link", "props": {"href": "javascript:alert(1)", "text": "Bad"}},
            ],
        }
        res = OpenJsonUiCompiler().compile(tree)
        self.assertFalse(res.valid)
        self.assertIn("UNSAFE_URL_XSS", {e.code for e in res.errors})
        self.assertNotIn("onclick", res.root.props)
        self.assertIn("&lt;script&gt;", res.root.props["title"])

    def test_grid_span_validation_and_row_overflow_warning(self):
        tree = {
            "type": "Row",
            "children": [
                {"type": "Column", "props": {"span": 8}},
                {"type": "Column", "props": {"span": 8}},
            ],
        }
        res = OpenJsonUiCompiler().compile(tree)
        self.assertTrue(res.valid)
        self.assertIn("ROW_GRID_OVERFLOW", {w.code for w in res.warnings})

        bad = {"type": "Column", "props": {"md": 15}}
        res_bad = OpenJsonUiCompiler().compile(bad)
        self.assertFalse(res_bad.valid)
        self.assertIn("INVALID_GRID_SPAN", {e.code for e in res_bad.errors})

    def test_depth_cap_and_node_cap(self):
        nested = {"type": "Text", "props": {"text": "leaf"}}
        for _ in range(5):
            nested = {"type": "Card", "children": [nested]}
        res = OpenJsonUiCompiler(max_depth=4).compile(nested)
        self.assertFalse(res.valid)
        self.assertIn("MAX_DEPTH_EXCEEDED", {e.code for e in res.errors})

        wide = {"type": "Row", "children": [{"type": "Text", "props": {"text": "x"}} for _ in range(10)]}
        res2 = OpenJsonUiCompiler(max_nodes=5).compile(wide)
        self.assertFalse(res2.valid)
        self.assertIn("MAX_NODES_EXCEEDED", {e.code for e in res2.errors})

    def test_heading_hierarchy_skip_warning_and_unknown_component(self):
        tree = {
            "type": "Page",
            "children": [
                {"type": "Heading", "props": {"level": 1, "text": "H1"}},
                {"type": "Heading", "props": {"level": 4, "text": "H4"}},
            ],
        }
        res = OpenJsonUiCompiler().compile(tree)
        self.assertTrue(res.valid)
        self.assertIn("HEADING_LEVEL_SKIP", {w.code for w in res.warnings})
        self.assertFalse(OpenJsonUiCompiler().compile({"type": "ScriptWidget"}).valid)

    def test_cli_demo_and_file_error(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["valid"])

        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "ui.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({"type": "Image", "props": {"src": "data:text/html,<svg/>"}}, fh)
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--tree-file", p])
            self.assertEqual(rc2, 1)
            self.assertFalse(json.loads(buf2.getvalue())["valid"])


if __name__ == "__main__":
    unittest.main()
