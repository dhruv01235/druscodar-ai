"""Clean sweep + static audit loop ke fix — regression test."""
import hashlib, os, pathlib, sys, tempfile, unittest, zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "loop.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())

from dhruvcoder import agents, cloud, db, providers, sharing, terminal, workspace
db.init_db()


class TestLoopFixes(unittest.TestCase):
    def test_rollback_traversal_band(self):
        with self.assertRaises(ValueError):
            workspace.rollback(999001, "snap-../../data")
        with self.assertRaises(ValueError):
            workspace.rollback(999001, "snap-/etc/passwd")

    def test_list_files_file_path_500_nahi(self):
        workspace.write_file(999002, "a.py", "print(1)\n")
        with self.assertRaises(FileNotFoundError):
            workspace.list_files(999002, "a.py")

    def test_share_sensitive_single_file_bhi_ruke(self):
        user = {"id": 999003, "plan": "free"}
        workspace.write_file(999003, "secret.py", "x=1\n")
        workspace.write_file(999003, "main.py", "print('hi')\n")
        with self.assertRaises(Exception):
            sharing.create_share(user, "secret.py")

    def test_terminal_git_output_band(self):
        self.assertEqual(terminal.classify("git log --output=/tmp/x"), "blocked")
        self.assertEqual(terminal.classify("git status"), "allowed")

    def test_demo_factorial_marks(self):
        self.assertIn("def factorial", agents._demo_python("factorial program banao", "x"))
        code = agents._demo_python("marks calculator percentage grade", "x")
        self.assertIn("Percentage", code); self.assertIn("Grade", code)

    def test_cloud_error_body_list(self):
        import urllib.error, io
        err = urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b'["list"]'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(cloud.CloudError):
                cloud._request("GET", "/api/me")

    def test_zip_freshness(self):
        zp = ROOT / "download" / "DruscodarAI-Windows.zip"
        if not zp.exists():
            self.skipTest("zip nahi bana")
        with zipfile.ZipFile(zp) as z:
            for name in z.namelist():
                if name.startswith("DruscodarAI/app/") and not name.endswith("/"):
                    rel = name[len("DruscodarAI/app/"):]
                    src = ROOT / rel
                    if src.exists():
                        self.assertEqual(
                            hashlib.sha256(z.read(name)).hexdigest(),
                            hashlib.sha256(src.read_bytes()).hexdigest(),
                            f"zip purana hai: {rel} — build_desktop dobara chalao")


if __name__ == "__main__":
    unittest.main()
