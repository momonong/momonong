"""Static exports only. Supply locally trusted templates. Never compile TeX.

The template checks catch format mistakes and common unsafe commands. They
cannot establish that an arbitrary TeX program is safe to run.
"""

import io
import os
import re
import stat
import zipfile
from contextlib import ExitStack
from pathlib import Path


TEMPLATES = {
    "agentic-systems": "engineering",
    "forward-deployed": "engineering",
    "technical-product": "product",
}
# Only cards with personal evidence and approved English copy in portfolio.py.
_NAMES = {
    "corning": "Corning GraphRAG",
    "oia": "NCKU Office of International Affairs LINE Chatbot",
    "gdg": "GDG on Campus NCKU NLP Training",
}
_ESCAPES = {
    **{c: "\\" + c for c in "#$%&_{}"},
    "\\": r"\textbackslash{}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_ESCAPE = str.maketrans(_ESCAPES)
_MAX_MAIN = 256 * 1024
_MAX_SELECTION = 64 * 1024
_SLOT = re.compile(r"^[ \t]*\\input\{selection\.tex\}[ \t]*\r?$", re.MULTILINE)
_UNSAFE = re.compile(
    r"\^\^|\\(?:@{0,2}input|include|includegraphics|includepdf|import|subimport|"
    r"openin|openout|read|readline|write|immediate|special|directlua|latelua|"
    r"shellescape|write18|inputminted|catcode|csname|pdfobj|pdfximage|pdffiledump)"
    r"(?![a-z@])",
    re.IGNORECASE,
)


def selection(diff: list[dict]) -> bytes:
    """Render just the approved title and sentence, in the reviewed order."""
    if not isinstance(diff, list) or not 1 <= len(diff) <= len(_NAMES):
        raise ValueError("請先選擇可匯出的作品。")
    lines = []
    seen = set()
    for row in diff:
        if not isinstance(row, dict):
            raise ValueError("作品格式不符。")
        project, after = row.get("project"), row.get("after")
        if not isinstance(project, str) or project not in _NAMES or project in seen:
            raise ValueError("作品重複或不在可匯出清單。")
        if (not isinstance(after, str) or not after.strip() or not after.isprintable()
                or len(after) > _MAX_SELECTION):
            raise ValueError("作品敘述須為單行、非空白的文字。")
        seen.add(project)
        lines.append(r"\SelectedEntry{%s}{%s}" % (_NAMES[project], after.translate(_ESCAPE)))
    content = ("\n".join(lines) + "\n").encode("utf-8")
    if len(content) > _MAX_SELECTION:
        raise ValueError("選材檔案過大。")
    return content


def _main(templates: Path, name: str) -> bytes:
    """Open every component relative to an already opened directory, no links."""
    path = templates / name
    if ".." in path.parts or not hasattr(os, "O_NOFOLLOW") or not os.supports_dir_fd:
        raise ValueError("模板目錄須支援安全的本機路徑。")
    with ExitStack() as stack:
        parent = None
        for part in path.parts:
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        info = os.stat("main.tex", dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _MAX_MAIN:
            raise ValueError("模板主檔須為非空的一般檔案，最多 256 KiB。")
        fd = os.open("main.tex", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as src:
            if not os.path.samestat(info, os.fstat(fd)):
                raise ValueError("模板主檔已變動，請重新確認。")
            raw = src.read(_MAX_MAIN + 1)
        if len(raw) != info.st_size:
            raise ValueError("模板主檔大小已改變。")
    return raw


def bundle(templates: Path, name: str, track: str, content: bytes) -> bytes:
    """Build a deterministic two-file ZIP. Never read a previous selection."""
    if not isinstance(name, str) or name not in TEMPLATES or TEMPLATES[name] != track:
        raise ValueError("模板與履歷方向不符。")
    if not isinstance(templates, Path) or not isinstance(content, bytes) or not 0 < len(content) <= _MAX_SELECTION:
        raise ValueError("請確認模板目錄與選材檔內容。")
    try:
        raw = _main(templates, name)
        main = raw.decode("utf-8")
        entries = content.decode("utf-8")
    except (OSError, UnicodeError):
        raise ValueError("請確認模板路徑與檔案編碼，禁止使用符號連結。") from None
    rest, count = _SLOT.subn("", main)
    if count != 1 or any(ord(c) < 32 and c not in "\r\n\t" for c in main) or _UNSAFE.search(rest):
        raise ValueError(r"主檔須恰有一行 \input{selection.tex}，且不能含其他外部讀寫指令。")
    if _UNSAFE.search(entries):
        raise ValueError("選材內容含不支援的指令。")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for filename, data in (("main.tex", raw), ("selection.tex", content)):
            archive.writestr(zipfile.ZipInfo(filename), data)
    return output.getvalue()
