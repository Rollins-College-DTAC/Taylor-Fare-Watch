#!/usr/bin/env python3
"""Build the portfolio: a web page, a PDF of it, and a slide deck with a PDF copy.

    uv run --with markdown python portfolio/build.py          # writes _site/; open _site/index.html
    uv run --with markdown python portfolio/build.py --pdf    # also prints the PDFs with Chrome or Edge

Edit site.toml, page.md and slides.md in this folder. Never edit _site/: it is rebuilt every
time, and GitHub Actions publishes it to GitHub Pages on every push (.github/workflows/portfolio.yml).
"""
from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
REVEAL = "https://cdn.jsdelivr.net/npm/reveal.js@5.1.0"
KATEX = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist"
EXTENSIONS = ["tables", "fenced_code", "attr_list", "md_in_html", "sane_lists"]
MATH = re.compile(r"\$\$.+?\$\$|\\\(.+?\\\)", re.S)
LINK_LABELS = [("app", "Live app"), ("slides", "Slides"), ("pdf", "PDF"), ("repo", "Code on GitHub"),
               ("video", "Overview video"), ("linkedin", "LinkedIn")]
BROWSERS = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{title}} · {{author}}</title>
<meta name="description" content="{{tagline}}">
<meta property="og:title" content="{{title}}">
<meta property="og:description" content="{{tagline}}">
<link rel="stylesheet" href="{{katex}}/katex.min.css">
<link rel="stylesheet" href="style.css">
<style>:root { --accent: {{accent}}; }</style>
</head>
<body>
<header class="hero">
  <p class="eyebrow">{{role}}</p>
  <h1>{{title}}</h1>
  <p class="tagline">{{tagline}}</p>
  <p class="byline">{{author}} · {{program}}</p>
  <nav class="links">{{links}}</nav>
</header>
<main>
{{body}}
</main>
<footer>
  <p>Built by {{author}} · {{program}}</p>
  <p>All data in this project is simulated: the generator invents every name, ID and number.</p>
</footer>
<script defer src="{{katex}}/katex.min.js"></script>
<script defer src="{{katex}}/contrib/auto-render.min.js"
  onload="renderMathInElement(document.body, {delimiters: [{left: '$$', right: '$$', display: true}, {left: '\\\\(', right: '\\\\)', display: false}]})"></script>
</body>
</html>
"""

SLIDES = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{title}} · slides</title>
<link rel="stylesheet" href="{{katex}}/katex.min.css">
<link rel="stylesheet" href="{{reveal}}/dist/reveal.css">
<link rel="stylesheet" href="{{reveal}}/dist/theme/white.css">
<link rel="stylesheet" href="slides.css">
<style>:root { --accent: {{accent}}; }</style>
</head>
<body>
<div class="reveal"><div class="slides">
{{slides}}
</div></div>
<div class="deck-footer">{{author}} · {{title}}</div>
<script src="{{katex}}/katex.min.js"></script>
<script src="{{katex}}/contrib/auto-render.min.js"></script>
<script src="{{reveal}}/dist/reveal.js"></script>
<script src="{{reveal}}/plugin/notes/notes.js"></script>
<script>
// Formulas are drawn before reveal.js starts, from the same pinned KaTeX as the page, so the
// PDF print never waits on a download (reveal's math plugin fetches katex@latest at startup).
renderMathInElement(document.querySelector(".slides"), {delimiters: [{left: "$$", right: "$$", display: true}, {left: "\\\\(", right: "\\\\)", display: false}]});
Reveal.initialize({hash: true, slideNumber: "c/t", width: 1280, height: 720, plugins: [RevealNotes]});
</script>
</body>
</html>
"""


# The slides PDF is printed from this plain page (one 16:9 page per slide, no reveal.js), because
# reveal's own print mode lays slides out asynchronously and headless Chrome can print too early.
SLIDES_PRINT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="{{katex}}/katex.min.css">
<link rel="stylesheet" href="slides.css">
<style>
:root { --accent: {{accent}}; }
@page { size: 13.333in 7.5in; margin: 0; }
html, body { margin: 0; }
.reveal .slides > section {
  box-sizing: border-box; width: 13.333in; height: 7.5in; padding: 0.7in 0.9in;
  display: flex; flex-direction: column; justify-content: center; overflow: hidden; break-after: page;
}
.reveal h1, .reveal h2 { margin: 0 0 .5em; font-weight: 700; line-height: 1.2; }
.reveal p { margin: .4em 0; }
.reveal .katex-display { text-align: center; }
.reveal aside.notes { display: none; }
</style>
</head>
<body>
<div class="reveal"><div class="slides">
{{slides}}
</div></div>
<script src="{{katex}}/katex.min.js"></script>
<script src="{{katex}}/contrib/auto-render.min.js"></script>
<script>
renderMathInElement(document.body, {delimiters: [{left: "$$", right: "$$", display: true}, {left: "\\\\(", right: "\\\\)", display: false}]});
</script>
</body>
</html>
"""


def fill(template, values):
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], template)


def to_html(text, site):
    """Markdown to HTML. Math in $$...$$ or \\(...\\) is left for KaTeX; [[pipeline]] becomes the flow strip."""
    saved = []

    def stash(m):
        saved.append(html.escape(m.group(0), quote=False))
        return f"MATHBLOCK{len(saved) - 1}X"

    out = markdown.markdown(MATH.sub(stash, text), extensions=EXTENSIONS)
    out = re.sub(r"MATHBLOCK(\d+)X", lambda m: saved[int(m.group(1))], out)
    return out.replace("<p>[[pipeline]]</p>", pipeline(site))


def pipeline(site):
    steps = site.get("pipeline", [])
    items = "".join(f"<li>{html.escape(step)}</li>" for step in steps)
    return f'<ol class="pipeline">{items}</ol>' if steps else ""


def links(site):
    urls = {**site.get("links", {}), "slides": "slides.html", "pdf": "case-study.pdf"}
    return "".join(f'<a href="{html.escape(urls[key])}">{label}</a>'
                   for key, label in LINK_LABELS if urls.get(key))


def slides_html(text, site):
    sections = []
    for chunk in re.split(r"^---\s*$", text, flags=re.M):
        if not chunk.strip() or chunk.lstrip().startswith("<!--") and chunk.strip().endswith("-->"):
            continue
        body, _, notes = chunk.partition("\nNote:")
        aside = f'<aside class="notes">{to_html(notes, site)}</aside>' if notes.strip() else ""
        sections.append(f"<section>\n{to_html(body, site)}\n{aside}\n</section>")
    return "\n".join(sections), len(sections)


def check(site, page, slides, count):
    """Warn about what a reader shouldn't see: leftover TODOs, missing images, a deck too long for 5 minutes."""
    warnings = []
    for name, text in [("site.toml", (HERE / "site.toml").read_text(encoding="utf-8")),
                       ("page.md", page), ("slides.md", slides)]:
        todo = [n for n, line in enumerate(text.splitlines(), 1) if "TODO" in line]
        if todo:
            warnings.append(f"{name}: {len(todo)} line(s) still say TODO, first at line {todo[0]}")
        for n, line in enumerate(text.splitlines(), 1):
            for image in re.findall(r"\]\((images/[^)\s]+)\)", line):
                if not (HERE / image).is_file():
                    warnings.append(f"{name}:{n} points to {image}, which isn't in portfolio/images/ "
                                    "(names are case-sensitive)")
    talk = site.get("talk_minutes", 5)
    if count > talk + 3:
        warnings.append(f"{count} slides for a {talk}-minute talk; about {talk + 2} fit")
    return warnings


def find_browser():
    for name in BROWSERS:
        path = shutil.which(name) or (name if Path(name).is_file() else None)
        if path:
            return path
    return None


def pdf_pages(path):
    return len(re.findall(rb"/Type\s*/Page[^s]", path.read_bytes())) if path.is_file() else 0


def print_pdf(browser, url, out, expected=1):
    """Print with headless Chrome; try once more with longer to load if pages are missing."""
    for budget in (20000, 60000):
        subprocess.run([browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        "--print-to-pdf-no-header", f"--virtual-time-budget={budget}",
                        "--run-all-compositor-stages-before-draw", f"--print-to-pdf={out}", url],
                       check=True, capture_output=True, timeout=180)
        if pdf_pages(out) >= expected:
            return None
    return f"{out.name} has {pdf_pages(out)} page(s), expected {expected}; the HTML version is fine to use"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="_site", help="output folder (default: _site)")
    parser.add_argument("--pdf", action="store_true", help="also print the page and slides to PDF")
    args = parser.parse_args()
    out = Path(args.out).resolve()

    site = tomllib.loads((HERE / "site.toml").read_text(encoding="utf-8"))
    page = (HERE / "page.md").read_text(encoding="utf-8")
    slides = (HERE / "slides.md").read_text(encoding="utf-8")
    values = {key: html.escape(str(site.get(key, ""))) for key in
              ("title", "tagline", "author", "role", "program", "accent")}
    values.update(katex=KATEX, reveal=REVEAL, links=links(site))

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("style.css", "slides.css"):
        shutil.copy(HERE / name, out / name)
    if (HERE / "images").is_dir():
        shutil.copytree(HERE / "images", out / "images")
    (out / ".nojekyll").write_text("")
    (out / "index.html").write_text(fill(PAGE, {**values, "body": to_html(page, site)}), encoding="utf-8")
    deck, count = slides_html(slides, site)
    (out / "slides.html").write_text(fill(SLIDES, {**values, "slides": deck}), encoding="utf-8")
    print(f"Wrote {out / 'index.html'} and {out / 'slides.html'} ({count} slides)")

    warnings = check(site, page, slides, count)
    if args.pdf:
        browser = find_browser()
        if not browser:
            print("No Chrome or Edge found, so no PDFs; GitHub Actions makes them when you push.")
        else:
            printable = out / "_slides-print.html"
            printable.write_text(fill(SLIDES_PRINT, {**values, "slides": deck}), encoding="utf-8")
            problems = [print_pdf(browser, (out / "index.html").as_uri(), out / "case-study.pdf"),
                        print_pdf(browser, printable.as_uri(), out / "slides.pdf", count)]
            printable.unlink()
            warnings += [p for p in problems if p]
            print(f"Wrote {out / 'case-study.pdf'} ({pdf_pages(out / 'case-study.pdf')} pages) and "
                  f"{out / 'slides.pdf'} ({pdf_pages(out / 'slides.pdf')} pages)")

    for warning in warnings:
        print(f"  check: {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
