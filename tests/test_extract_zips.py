import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.extract_zips import extract_archive


class ExtractArchiveTests(unittest.TestCase):
    def test_extracts_regular_nested_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_path = root / "sample.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("docs/readme.txt", "hello")

            destination = root / "output"
            extract_archive(archive_path, destination)
            self.assertEqual((destination / "docs/readme.txt").read_text(), "hello")

    def test_rejects_parent_directory_traversal(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            archive_path = root / "unsafe.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../outside.txt", "not allowed")

            with self.assertRaisesRegex(ValueError, "Unsafe ZIP entry path"):
                extract_archive(archive_path, root / "output")
            self.assertFalse((root / "outside.txt").exists())


if __name__ == "__main__":
    unittest.main()
