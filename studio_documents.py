"""Bounded local extraction for operator-supplied original Studio scripts."""
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile

ARCHIVE_LIMIT = 16 * 1024 * 1024
TEXT_LIMIT = 1024 * 1024
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ChapterText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.body = False
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.body = True
        if tag in {"script", "style", "svg"}:
            self.skip += 1
        if self.body and not self.skip and tag in {"p", "br", "li", "h1", "h2", "h3", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "body":
            self.body = False
        if tag in {"script", "style", "svg"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if self.body and not self.skip:
            self.parts.append(data)


def member(archive, name, limit=TEXT_LIMIT):
    if not name or name.startswith("/") or any(part == ".." for part in name.split("/")):
        raise ValueError("Invalid document member")
    with archive.open(name) as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("Document member exceeds extraction limit")
    return content


def xml(archive, name):
    content = member(archive, name)
    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise ValueError("Document XML contains unsupported declarations")
    return ElementTree.fromstring(content)


def docx(archive):
    root = xml(archive, "word/document.xml")
    paragraphs = []
    for paragraph in root.iter(WORD_NS + "p"):
        fragments = []
        for node in paragraph.iter():
            if node.tag == WORD_NS + "t":
                fragments.append(node.text or "")
            elif node.tag == WORD_NS + "tab":
                fragments.append("\t")
            elif node.tag in {WORD_NS + "br", WORD_NS + "cr"}:
                fragments.append("\n")
        paragraphs.append("".join(fragments))
    return "\n".join(paragraphs)


def epub(archive):
    from urllib.parse import unquote, urlsplit
    root = xml(archive, "META-INF/container.xml")
    package = root.find(".//{*}rootfile").attrib["full-path"]
    tree = xml(archive, package)
    paths = {item.get("id"):item.get("href") for item in tree.findall("./{*}manifest/{*}item")}
    spine = tree.findall("./{*}spine/{*}itemref")
    if not 1 <= len(spine) <= 200:
        raise ValueError("EPUB spine must contain 1–200 chapters")
    parts = []
    remaining = TEXT_LIMIT
    for chapter in spine:
        href = urlsplit(paths[chapter.get("idref")])
        if href.scheme or href.netloc:
            raise ValueError("EPUB chapter must be internal")
        path = str(PurePosixPath(package).parent / unquote(href.path))
        data = member(archive, path, remaining)
        remaining -= len(data)
        parser = ChapterText()
        parser.feed(data.decode("utf-8-sig"))
        parser.close()
        parts.append("".join(parser.parts))
    return "\n\n".join(parts)


def extract(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or not 0 < path.stat().st_size <= ARCHIVE_LIMIT:
        raise ValueError("Document must be a regular file of at most 16 MiB")
    kind = path.suffix.lower()
    if kind == ".txt":
        if path.stat().st_size > TEXT_LIMIT:
            raise ValueError("Text file exceeds 1 MiB")
        text = path.read_text(encoding="utf-8-sig")
    elif kind in {".docx", ".epub"}:
        with ZipFile(path) as archive:
            text = docx(archive) if kind == ".docx" else epub(archive)
    elif kind == ".pdf":
        info = subprocess.check_output(["pdfinfo", str(path)], timeout=20, text=True)
        pages = next((line.split()[1] for line in info.splitlines() if line.startswith("Pages:")), "0")
        if not 1 <= int(pages) <= 200:
            raise ValueError("PDF exceeds the 200-page extraction limit")
        with tempfile.TemporaryFile() as out:
            subprocess.run(["pdftotext", "-f", "1", "-l", "200", "-enc", "UTF-8",
                            str(path), "-"], stdout=out, stderr=subprocess.PIPE, check=True, timeout=60)
            out.seek(0)
            data = out.read(TEXT_LIMIT + 1)
            if len(data) > TEXT_LIMIT:
                raise ValueError("Extracted PDF text exceeds 1 MiB")
            text = data.decode("utf-8")
    else:
        raise ValueError("Supported documents are TXT, DOCX, EPUB and text PDF")
    if not text.strip():
        raise ValueError("Document has no extractable text")
    return text
