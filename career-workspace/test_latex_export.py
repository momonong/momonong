"""Offline tests with throwaway templates and synthetic rewrite sentences."""

import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from latex_export import TEMPLATES, bundle, selection


_SLOT = rb"\input{selection.tex}"
_MAIN = b"\\documentclass{article}\r\n\\begin{document}\r\n  " + _SLOT + b"\r\n\\end{document}\r\n"
_ROW = {"project": "gdg", "after": "Explained a toy workflow."}


class SelectionTests(unittest.TestCase):
    def test_only_after_in_review_order(self):
        rows = [
            {**_ROW, "before": "OLD", "refs": ["PRIVATE"], "name": "UNTRUSTED"},
            {"project": "oia", "after": "Designed a mock report."},
        ]
        self.assertEqual(
            selection(rows),
            b"\\SelectedEntry{GDG on Campus NCKU NLP Training}{Explained a toy workflow.}\n"
            b"\\SelectedEntry{NCKU Office of International Affairs LINE Chatbot}{Designed a mock report.}\n",
        )

    def test_escape_once(self):
        content = selection([{"project": "corning", "after": r"A&B 50% $1 #2 _ {x} ~ ^^ \input{foo}"}])
        expected = (r"\SelectedEntry{Corning GraphRAG}{A\&B 50\% \$1 \#2 \_ \{x\} \textasciitilde{} "
                    r"\textasciicircum{}\textasciicircum{} \textbackslash{}input\{foo\}}")
        self.assertEqual(content.decode(), expected + "\n")

    def test_reject_incomplete_or_unsupported(self):
        for rows in ([], [_ROW, _ROW], [None], [{}], [{"project": "unknown", "after": "Text"}],
                     [{"project": "club", "after": "Unverified."}]):
            with self.assertRaises(ValueError):
                selection(rows)
        for text in (None, " ", "split\nline", "hidden\x00", "x" * 65536, "^" * 10000):
            with self.assertRaises(ValueError):
                selection([{**_ROW, "after": text}])


class BundleTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "templates"
        self.name = "agentic-systems"
        self.folder = self.root / self.name
        self.folder.mkdir(parents=True)
        self.main = self.folder / "main.tex"
        self.content = selection([_ROW])

    def make(self):
        return bundle(self.root, self.name, "engineering", self.content)

    def test_only_two_static_files_and_no_changes(self):
        for name, track in TEMPLATES.items():
            with self.subTest(name=name):
                folder = self.root / name
                folder.mkdir(exist_ok=True)
                (folder / "main.tex").write_bytes(_MAIN)
                (folder / "selection.tex").write_bytes(b"STALE")
                (folder / "notes.txt").write_bytes(b"PRIVATE")
                data = bundle(self.root, name, track, self.content)
                self.assertEqual(data, bundle(self.root, name, track, self.content))
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    self.assertEqual(archive.namelist(), ["main.tex", "selection.tex"])
                    self.assertEqual(archive.read("main.tex"), _MAIN)
                    self.assertEqual(archive.read("selection.tex"), self.content)
                self.assertEqual((folder / "selection.tex").read_bytes(), b"STALE")
                self.assertEqual((folder / "main.tex").read_bytes(), _MAIN)

    def test_bad_route_size_or_path(self):
        with self.assertRaises(ValueError):
            self.make()
        self.main.mkdir()
        with self.assertRaises(ValueError):
            self.make()
        self.main.rmdir()
        self.main.write_bytes(_MAIN)
        for name, track in (("../agentic-systems", "engineering"), ("bad", "engineering"), (self.name, "product")):
            with self.assertRaises(ValueError):
                bundle(self.root, name, track, self.content)
        for content in (b"", b"x" * 65537, b"\xff", br"\write18{test}"):
            with self.assertRaises(ValueError):
                bundle(self.root, self.name, "engineering", content)

    def test_links_in_any_opened_component(self):
        real = self.root / "synthetic.tex"
        real.write_bytes(_MAIN)
        self.main.symlink_to(real)
        with self.assertRaises(ValueError):
            self.make()
        self.main.unlink()
        self.main.write_bytes(_MAIN)
        (self.root / "forward-deployed").symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            bundle(self.root, "forward-deployed", "engineering", self.content)
        alias = self.root.parent / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            bundle(alias, self.name, "engineering", self.content)

    def test_invalid_main(self):
        for data in (
            b"", b"no slot", b"% " + _SLOT, _SLOT + b" text", _SLOT + b"\n" + _SLOT,
            _SLOT + b"\n" + br"\input{other.tex}", _SLOT + b"\n" + br"\immediate\write18{test}",
            _SLOT + b"\n" + br"\openin1=other", _SLOT + b"\n" + br"\directlua{test}",
            _SLOT + b"\n\x00", _SLOT + b"\n\xff", _SLOT + b"\n" + b"x" * 262144,
        ):
            self.main.write_bytes(data)
            with self.assertRaises(ValueError):
                self.make()


if __name__ == "__main__":
    unittest.main()
