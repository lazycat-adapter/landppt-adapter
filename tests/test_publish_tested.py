import hashlib
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.ci.publish_tested import PACKAGE, STATE, read, record_review, verify


class FirstPublication(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def write(self, path, data):
        Path(path).write_text(yaml.safe_dump(data))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.candidate = Path("candidate")
        self.candidate.mkdir()
        source = dict(kind="git", ref="refs/tags/v0.5.1", revision="e" * 40, version="0.5.1", tag="v0.5.1")
        self.write(STATE, {"version": 2, "source": source})
        binding = dict(id="web", service="web", source="ghcr.io/sligter/landppt:{source_version}")
        self.write("lazycat-action.yml", {"images": [binding]})
        Path("content").mkdir()
        Path("content/start.py").write_text("pass\n")
        self.git("add", "--", str(STATE), "lazycat-action.yml", "content")
        self.git("commit", "-qm", "source")
        self.head = self.git("rev-parse", "HEAD")
        runtime = "registry.lazycat.cloud/peter/sligter/landppt:abc"
        meta = {"version": "0.5.1", "package": PACKAGE}
        self.write(self.candidate / "package.yml", meta)
        self.write(self.candidate / "lzc-manifest.yml", {"services": {"web": {"image": runtime}}})
        artifact = self.candidate / (PACKAGE + "-v0.5.1.lpk")
        with tarfile.open(artifact, mode="w") as lpk:
            for name in ("package.yml", "lzc-manifest.yml"):
                lpk.add(self.candidate / name, arcname=name.removeprefix("lzc-"))
        self.sha = hashlib.sha256(artifact.read_bytes()).hexdigest()
        digest = "sha256:" + "b" * 64
        image = dict(id="web", source_ref="ghcr.io/sligter/landppt:0.5.1@" + digest,
                     source_digest=digest, runtime_ref=runtime)
        self.lock = dict(version=2, status="packaged", source=source, images=[image],
                         fingerprint="sha256:" + "a" * 64, application={**meta, "lpk_sha256": self.sha})
        self.write(self.candidate / "packaged.lock.yml", self.lock)

    def test_allows_ci_only_edits_and_retries_same_persisted_package(self):
        Path("README.md").write_text("release notes")
        self.git("add", "README.md")
        self.git("commit", "-qm", "notes")
        version, lpk = verify(self.candidate, self.sha, self.head)
        self.assertEqual(version, "0.5.1")
        self.assertTrue(lpk.is_file())
        self.assertEqual(read(STATE), self.lock)
        self.git("add", str(STATE), "package.yml", "lzc-manifest.yml")
        self.git("commit", "-qm", "packaged")
        self.assertEqual(verify(self.candidate, self.sha, self.head), (version, lpk))
        self.lock["application"]["lpk_sha256"] = "0" * 64
        self.write(STATE, self.lock)
        with self.assertRaisesRegex(ValueError, "Another release"):
            verify(self.candidate, self.sha, self.head)

    def test_rejects_changed_production_inputs_and_wrong_device_sha(self):
        with self.assertRaisesRegex(ValueError, "Device SHA"):
            verify(self.candidate, "0" * 64, self.head)
        Path("content/start.py").write_text("exit()\n")
        self.git("commit", "-qam", "new runtime")
        with self.assertRaises(subprocess.CalledProcessError):
            verify(self.candidate, self.sha, self.head)
        self.assertNotIn("status", read(STATE))

    def test_rejects_different_image_lock_and_different_lpk_bytes(self):
        self.lock["images"][0]["runtime_ref"] = "ghcr.io/sligter/landppt:0.5.1"
        self.write(self.candidate / "packaged.lock.yml", self.lock)
        with self.assertRaisesRegex(ValueError, "Wrong delivered image"):
            verify(self.candidate, self.sha, self.head)
        next(self.candidate.glob("*.lpk")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256 differ"):
            verify(self.candidate, self.sha, self.head)

    def test_receipt_must_match_version_and_hash_before_state_is_updated(self):
        self.lock.update(status="submitted", reviews=[dict(application_version="0.5.1", lpk_sha256=self.sha)])
        self.write(STATE, self.lock)
        review = {"id": 7, "status": 0, "created_at": "2026-12-03T07:00:00Z",
                  "version": {"package": PACKAGE, "name": "0.5.1", "pkg_hash": "wrong"}}
        result = {"errorCode": 0, "data": {"items": [{"id": 1, "version": None}, review]}}
        with self.assertRaisesRegex(ValueError, "Expected one official review"):
            record_review(result, self.sha)
        review["version"]["pkg_hash"] = self.sha
        self.assertIn("#7 · waiting", record_review(result, self.sha))
        self.assertEqual(read(STATE)["reviews"][0]["id"], 7)
