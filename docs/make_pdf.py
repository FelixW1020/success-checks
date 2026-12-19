"""Markdown -> PDF for the report and the logbook, through HTML and headless Chrome.

  uv run --no-project --with markdown python docs/make_pdf.py report.md docs/report.pdf
  uv run --no-project --with markdown python docs/make_pdf.py logbook.md docs/logbook.pdf

Needs Google Chrome (or set CHROME to another Chromium binary)."""
import os
import re
import subprocess
import sys
import tempfile

import markdown

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.42; color: #111; }
h1 { font-size: 20pt; margin: 0 0 6pt; }
h2 { font-size: 14pt; margin: 20pt 0 6pt; border-bottom: 1px solid #999; padding-bottom: 2pt; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14pt 0 4pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
table { border-collapse: collapse; margin: 8pt 0; font-size: 9.5pt; width: 100%; }
th, td { border: 1px solid #999; padding: 3pt 5pt; text-align: left; vertical-align: top; }
th { background: #eee; }
tr { break-inside: avoid; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.8pt; background: #f3f3f3; padding: 0 2pt; }
pre { background: #f3f3f3; padding: 6pt 8pt; font-size: 8.3pt; line-height: 1.3; white-space: pre-wrap; word-break: break-word; }
pre code { background: none; padding: 0; font-size: inherit; }
blockquote { border-left: 3px solid #999; margin: 8pt 0; padding: 0 10pt; color: #222; }
img { max-width: 100%; }
hr { border: 0; border-top: 1px solid #999; margin: 14pt 0; }
"""


ITEM = re.compile(r"^( *)([-*]|\d+\.) ")


def tidy(text):
    """GitHub-style lists for python-markdown: a blank line before a list that follows a paragraph, and nested items
    indented by four spaces where the source uses two. Fenced and indented code is left alone."""
    out, fenced, code, prev = [], False, False, ""
    for line in text.split("\n"):
        code = line.startswith("    ") and (code or not prev.strip())  # an indented code block starts after a blank line
        if not code and line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced or code else ITEM.match(line)
        if m:
            if prev.strip() and not ITEM.match(prev) and not prev.startswith(" "):
                out.append("")
            line = " " * (2 * len(m.group(1))) + line.lstrip(" ")
        out.append(line)
        prev = line
    return "\n".join(out)


def main():
    src, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    body = markdown.markdown(tidy(open(src).read()), extensions=["tables", "fenced_code", "sane_lists"])
    html = "<!doctype html><html><head><meta charset='utf-8'><base href='file://%s/'><style>%s</style></head><body>%s</body></html>" % (
        os.path.dirname(src), CSS, body)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(html)
    try:
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--print-to-pdf=" + out, "file://" + f.name],
                       check=True, capture_output=True)
    finally:
        os.unlink(f.name)
    print(out)


if __name__ == "__main__":
    main()
