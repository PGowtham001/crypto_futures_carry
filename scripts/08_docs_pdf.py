"""
Render README.md and RESEARCH_LOG.md to PDF (docs/*.pdf), figures included.

    python scripts/08_docs_pdf.py

Markdown -> HTML with python-markdown, then headless Chromium (playwright) prints it.
The HTML is written next to the markdown so relative image paths resolve.
"""
import sys
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
body { font-family: "Helvetica Neue", Arial, sans-serif; font-size: 10pt; line-height: 1.45;
       color: #1d1d1f; max-width: 100%; }
h1 { font-size: 19pt; margin: 0 0 6pt; border-bottom: 2px solid #1d1d1f; padding-bottom: 4pt; }
h2 { font-size: 13.5pt; margin: 16pt 0 5pt; border-bottom: 1px solid #ccc; padding-bottom: 2pt; }
h3 { font-size: 11.5pt; margin: 13pt 0 4pt; page-break-after: avoid; }
p, li { orphans: 3; widows: 3; }
ul, ol { padding-left: 18pt; margin: 4pt 0; }
li { margin: 1.5pt 0; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.6pt; background: #f2f2f4;
       padding: 0 2px; border-radius: 2px; }
pre { background: #f5f5f7; border: 1px solid #e2e2e6; padding: 7pt 9pt; border-radius: 3px;
      font-size: 8.4pt; line-height: 1.35; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; margin: 6pt 0 9pt; font-size: 8.8pt; width: 100%;
        page-break-inside: avoid; }
th, td { border: 1px solid #d0d0d6; padding: 3pt 5pt; vertical-align: top; text-align: left; }
th { background: #f0f0f3; }
tr:nth-child(even) td { background: #fafafb; }
img { max-width: 100%; height: auto; display: block; margin: 6pt auto; page-break-inside: avoid; }
hr { border: none; border-top: 1px solid #ccc; margin: 12pt 0; }
a { color: #0b57d0; text-decoration: none; }
"""


def render(md_path, pdf_path, page):
    body = markdown.markdown(md_path.read_text(encoding="utf-8"),
                             extensions=["tables", "fenced_code", "sane_lists"])
    # side-by-side images in the README are sized for a wide screen; stack them on paper
    body = body.replace('width="720"', "").replace('width="520"', 'style="max-width:75%"') \
               .replace('width="420"', 'style="max-width:65%"')
    title = md_path.stem.replace("_", " ").title()
    html = md_path.with_suffix(".print.html")
    html.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
                    f"<style>{CSS}</style></head><body>{body}</body></html>", encoding="utf-8")
    try:
        page.goto(html.resolve().as_uri())
        page.wait_for_load_state("networkidle")
        foot = (f"<div style='font-size:7pt;width:100%;padding:0 15mm;color:#888;"
                f"display:flex;justify-content:space-between'><span>{ROOT.name} / {md_path.name}</span>"
                f"<span><span class='pageNumber'></span> / <span class='totalPages'></span></span></div>")
        page.pdf(path=str(pdf_path), format="A4", print_background=True,
                 display_header_footer=True, header_template="<span></span>", footer_template=foot,
                 margin={"top": "16mm", "bottom": "18mm", "left": "15mm", "right": "15mm"})
    finally:
        html.unlink()


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for name in ("README.md", "RESEARCH_LOG.md"):
            out = DOCS / name.replace(".md", ".pdf")
            render(ROOT / name, out, page)
            print("wrote", out.relative_to(ROOT))
        browser.close()
    sys.exit(0)
