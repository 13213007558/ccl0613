#!/usr/bin/env python3
from pathlib import Path
import shutil
import textwrap

from jinja2 import Environment
from jinja2 import FileSystemLoader
from markupsafe import Markup
import pygments.formatters.html
import pygments.lexers.python

import pdoc.render

here = Path(__file__).parent

if __name__ == "__main__":
    demo = here / ".." / "test" / "testdata" / "demo.py"
    env = Environment(
        loader=FileSystemLoader([here, here / ".." / "pdoc" / "templates"]),
        autoescape=True,
    )

    lexer = pygments.lexers.python.PythonLexer()
    formatter = pygments.formatters.html.HtmlFormatter(style="friendly")
    pygments_css = formatter.get_style_defs()
    example_html = Markup(pygments.highlight(demo.read_text("utf8"), lexer, formatter))

    (here / "index.html").write_bytes(
        env.get_template("index.html.jinja2")
        .render(
            example_html=example_html,
            pygments_css=pygments_css,
            __version__=pdoc.__version__,
        )
        .encode()
    )

    if (here / "docs").is_dir():
        shutil.rmtree(here / "docs")

    # Render standalone demo (without any configuration)
    pdoc.pdoc(
        demo,
        output_directory=here / "docs",
    )
    (here / "docs" / "demo.html").rename(here / "docs" / "demo-standalone.html")

    # Render main docs
    pdoc.render.configure(
        edit_url_map={
            "pdoc": "https://github.com/mitmproxy/pdoc/blob/main/pdoc/",
            "demo": "https://github.com/mitmproxy/pdoc/blob/main/test/testdata/demo",
            "demo_long": "https://github.com/mitmproxy/pdoc/blob/main/test/testdata/demo_long",
        },
        favicon="/favicon.svg",
        logo="/logo.svg",
        logo_link="https://pdoc.dev",
        footer_text=f"pdoc {pdoc.__version__}",
    )

    pdoc.pdoc(
        "pdoc",
        demo,
        here / ".." / "test" / "testdata" / "demo_long.py",
        output_directory=here / "docs",
    )

    # Render dark mode example
    pdoc.render.configure(template_directory=here / ".." / "examples" / "dark-mode")
    pdoc.pdoc(demo, output_directory=here / "docs" / "dark-mode")

    # Render math example
    pdoc.render.configure(
        math=True,
        logo="/logo.svg",
        logo_link="https://pdoc.dev",
        edit_url_map={
            "math_demo": "https://github.com/mitmproxy/pdoc/blob/main/test/testdata/math_demo"
        },
    )
    pdoc.pdoc(
        here / ".." / "test" / "testdata" / "math_demo.py",
        output_directory=here / "docs" / "math",
    )

    # Render mermaid example
    pdoc.render.configure(
        mermaid=True,
        logo="/logo.svg",
        logo_link="https://pdoc.dev",
        edit_url_map={
            "math_demo": "https://github.com/mitmproxy/pdoc/blob/main/test/testdata/mermaid_demo"
        },
    )
    pdoc.pdoc(
        here / ".." / "test" / "testdata" / "mermaid_demo.py",
        output_directory=here / "docs" / "mermaid",
    )

    # Render examples index page
    examples = [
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
    (here / "docs" / "examples.html").write_bytes(
        env.get_template("examples.html.jinja2")
        .render(examples=examples)
        .encode()
    )

    # Add sitemap.xml
    with (here / "sitemap.xml").open("w", newline="\n") as f:
        f.write(
            textwrap.dedent(
                """
        <?xml version="1.0" encoding="utf-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
           xsi:schemaLocation="http://www.sitemaps.org/schemas/sitemap/0.9 http://www.sitemaps.org/schemas/sitemap/0.9/sitemap.xsd">
        """
            ).strip()
        )
        for file in here.glob("**/*.html"):
            if file.name.startswith("_"):
                continue
            filename = str(file.relative_to(here).as_posix()).replace("index.html", "")
            f.write(f"""\n<url><loc>https://pdoc.dev/{filename}</loc></url>""")
        f.write("""\n</urlset>""")
