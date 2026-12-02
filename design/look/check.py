#!/usr/bin/env python3
"""Checks that the pages in this folder are complete and load nothing from the network."""
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARKS = ["buildberry", "agent"]
TEXT = {".html", ".css", ".js", ".md", ".svg", ".py", ".txt"}
PAGE = {".html", ".css", ".js", ".svg"}
OLD_NAME = "flow" + "sync"
SVG = "{http://www.w3.org/2000/svg}svg"
problems = []


class Links(HTMLParser):
    """Collects the files an HTML page loads."""

    def __init__(self):
        super().__init__()
        self.files = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("src", "href") and value and not value.startswith("#"):
                self.files.append(value)


def read(name):
    path = HERE / name
    if not path.is_file():
        problems.append(f"{name} is missing")
        return ""
    return path.read_text(encoding="utf-8")


def need(page, files):
    for name in files:
        if not re.match(r"[a-z]+:", name) and not (HERE / name).is_file():
            problems.append(f"{page} names {name}, which is missing")


for name in ("ux.md", "research.md", "motion.js", "app.js", "data.js", "icons.js"):
    read(name)

links = Links()
links.feed(read("index.html"))
need("index.html", links.files)
need("style.css", re.findall(r"url\(['\"]?([^'\")]+)", read("style.css")))

# every address in the README is a page or a board state in views.js
views = read("views.js")
pages = set(re.findall(r"(\w+): \w+View\b", views))
board = re.search(r"const BOARD = \{(.*?)\n\};", views, re.S)
states = set(re.findall(r"^\s+'?([\w-]+)'?: \[", board.group(1), re.M)) if board else set()
for page, state in re.findall(r"`#(\w+)(?:/([\w-]+))?`", read("README.md")):
    if page not in pages or (page == "board" and state and state not in states):
        problems.append(f"README.md names #{page}{'/' + state if state else ''}, which is missing")

icons = set(re.findall(r'<symbol id="([^"]+)"', read("icons.js")))
for name in re.findall(r"icon\('([\w-]+)'\)", views):
    if name not in icons:
        problems.append(f"views.js uses the icon {name}, which is missing")

for mark in MARKS:
    svg = read(f"marks/{mark}.svg")
    try:
        if svg and ET.fromstring(svg).tag != SVG:
            problems.append(f"marks/{mark}.svg is not an SVG")
    except ET.ParseError as error:
        problems.append(f"marks/{mark}.svg does not parse: {error}")

agent = re.search(r"const AGENT = '(\w+)'", read("data.js"))
if not agent:
    problems.append("data.js doesn't name the agent")

for path in sorted(p for p in HERE.rglob("*") if p.is_file() and p.suffix in TEXT):
    text, name = path.read_text(encoding="utf-8"), path.relative_to(HERE)
    if OLD_NAME in text.lower() or OLD_NAME in str(name).lower():
        problems.append(f"{name} has the old product name")
    if agent and len(re.findall(rf"\b{agent[1]}\b", text)) != (1 if path.name == "data.js" else 0):
        problems.append(f"{name} spells out the agent's name instead of taking it from data.js")
    if path.suffix in PAGE:
        if re.search(r"[\u0900-\u097f]", text):
            problems.append(f"{name} has Hindi script, and talk is shown in English letters")
        for url in re.findall(r"https?://[^\s\"'`)<]+", text):
            if url != "http://www.w3.org/2000/svg":
                problems.append(f"{name} names {url}, outside this folder")

if problems:
    print("\n".join(problems))
    sys.exit(1)
print(f"design/look is complete: {len(pages)} pages, {len(states)} board states, {len(MARKS)} marks")
