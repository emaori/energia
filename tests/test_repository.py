"""Check real Git ignore behavior without creating private files."""

from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RepositoryBoundaryTests(unittest.TestCase):
    def test_private_artifacts_are_ignored_and_source_is_not(self):
        private = [
            "data/archive.sqlite", "data/originals/invoice.pdf", "originals/invoice.PDF",
            "sources/invoices.json", "backups/archive.zip", "private/anything.txt",
            "invoice.pdf", "invoice.Pdf", "export.csv", "export.Csv", "records.json", "records.Json", "archive.sqlite3",
            "archive.sqlite-wal", "archive.db", ".env", ".env.local", "credentials.txt",
            "key.pem", "ui/assets/data.js", "src/energia/invoice.pdf", "src/energia/records.json",
        ]
        source = ["README.md", "LICENSE", "pyproject.toml", ".env.example", "src/energia/server.py", "src/energia/ui/assets/app.js", "docs/test-plan.md"]
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "--stdin"], cwd=ROOT,
            input="\n".join(private + source) + "\n", text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(result.stdout.splitlines()), set(private))
