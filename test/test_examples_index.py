#!/usr/bin/env python3
"""End-to-end test for the examples index page (docs/examples.html.jinja2).

Validates that the examples index page renders correctly and contains
all expected example entries with proper descriptions and links.
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment
from jinja2 import FileSystemLoader
import pytest

here = Path(__file__).parent.absolute()
docs_dir = here.parent / "docs"
snapshot_dir = here / "testdata"

# The same example data used by docs/make.py.
EXAMPLES = [
    {
        "name": "Custom Template",
        "description": "Customize pdoc's default Jinja2 template: override blocks, add favicons, "
        "control member visibility, and inject environment variables.",
        "command": "pdoc -t ./examples/custom-template mypackage",
        "source_url": "https://github.com/mitmproxy/pdoc/tree/main/examples/custom-template",
        "demo_url": None,
    },
    {
        "name": "Dark Mode",
        "description": "Style pdoc with a dark color theme by overriding CSS custom properties "
        "in theme.css and syntax-highlighting.css.",
        "command": "cd examples/dark-mode && pdoc -t . mypackage",
        "source_url": "https://github.com/mitmproxy/pdoc/tree/main/examples/dark-mode",
        "demo_url": "/docs/dark-mode/demo.html",
    },
    {
        "name": "Library Usage",
        "description": "Use pdoc as a Python library to programmatically patch docstrings and "
        "render documentation — useful for pybind11 and PyO3 projects.",
        "command": "python examples/library-usage/make.py",
        "source_url": "https://github.com/mitmproxy/pdoc/tree/main/examples/library-usage",
        "demo_url": None,
    },
    {
        "name": "MkDocs Integration",
        "description": "Embed pdoc-generated API docs inside an MkDocs site by stripping "
        "pdoc's HTML frame and renaming output to .md files.",
        "command": "python examples/mkdocs/make.py && mkdocs serve",
        "source_url": "https://github.com/mitmproxy/pdoc/tree/main/examples/mkdocs",
        "demo_url": None,
    },
]


def _render_examples_index() -> str:
    env = Environment(
        loader=FileSystemLoader([docs_dir, docs_dir / ".." / "pdoc" / "templates"]),
        autoescape=True,
    )
    return env.get_template("examples.html.jinja2").render(examples=EXAMPLES)


@pytest.fixture(scope="module")
def rendered_index() -> str:
    return _render_examples_index()


class TestExamplesIndexPage:
    """Snapshot and content checks for the examples index page."""

    def test_snapshot(self, rendered_index: str):
        """Rendered HTML must match the stored snapshot."""
        snapshot_file = snapshot_dir / "examples_index.html"
        expected = snapshot_file.read_text("utf8")
        assert rendered_index == expected, (
            "Rendered examples index page does not match snapshot. "
            "Run `python3 test/test_examples_index.py` to update."
        )

    @pytest.mark.parametrize("name", [ex["name"] for ex in EXAMPLES])
    def test_example_name_present(self, rendered_index: str, name: str):
        assert name in rendered_index

    @pytest.mark.parametrize("ex", EXAMPLES, ids=[e["name"] for e in EXAMPLES])
    def test_example_source_link(self, rendered_index: str, ex: dict):
        assert ex["source_url"] in rendered_index

    def test_dark_mode_demo_link(self, rendered_index: str):
        """Dark mode is the only example with a live demo; verify the link."""
        assert "/docs/dark-mode/demo.html" in rendered_index

    def test_third_party_section(self, rendered_index: str):
        assert "Third-Party Examples" in rendered_index
        assert "mitmproxy" in rendered_index

    def test_back_to_homepage_link(self, rendered_index: str):
        assert 'href="/"' in rendered_index

    def test_api_docs_link(self, rendered_index: str):
        assert "/docs/pdoc.html" in rendered_index


if __name__ == "__main__":
    """Update the examples index snapshot."""
    rendered = _render_examples_index()
    snapshot_file = snapshot_dir / "examples_index.html"
    snapshot_file.write_bytes(rendered.encode())
    print(f"Snapshot written to {snapshot_file}")
