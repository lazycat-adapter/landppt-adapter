import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def document(name):
    return yaml.safe_load((ROOT / name).read_text())


class DeploymentContract(unittest.TestCase):
    def setUp(self):
        self.manifest = document("lzc-manifest.yml")
        self.app = self.manifest["application"]
        self.services = self.manifest["services"]

    def test_every_service_is_delivered_by_the_official_image_copier(self):
        images = document("lazycat-action.yml")["images"]
        self.assertEqual(len(images), len(self.services))
        self.assertEqual(set(self.services), {image["service"] for image in images})
        self.assertTrue(all(image["delivery"]["mode"] == "lazycat" for image in images))
        source = {image["service"]: image["source"] for image in images}
        self.assertEqual(source["landppt"], source["worker"])

    def test_sensitive_paths_require_platform_login(self):
        for path in ("/", "/auth/login", "/auth/profile", "/api/config/all",
                     "/api/projects/demo/share/generate", "/__lazycat_file_bridge/files", "/temp/input"):
            self.assertFalse(any(path.startswith(prefix) for prefix in self.app["public_path"]), path)
        self.assertIn("/share/", self.app["public_path"])
        self.assertIn("/api/share/", self.app["public_path"])
        for inject in self.app["injects"]:
            if any("auth-" in a["src"] or "file-bridge" in a["src"] for a in inject["do"]):
                self.assertTrue(inject["auth_required"])
            for action in inject["do"]:
                path = action["src"].removeprefix("file:///lzcapp/pkg/")
                self.assertTrue((ROOT / path).is_file(), path)

    def test_data_survives_independent_service_recreation(self):
        mounts = set(self.services["landppt"]["binds"])
        self.assertEqual(mounts, set(self.services["worker"]["binds"]))
        self.assertIn("/lzcapp/var/postgres:/var/lib/postgresql/data", self.services["postgres"]["binds"])
        self.assertIn("/lzcapp/var/minio:/data", self.services["minio"]["binds"])
        self.assertIn("/lzcapp/var/pptx-render-spool:/spool", self.services["pptx-renderer"]["binds"])

    def test_initial_password_is_chosen_at_install(self):
        param, = document("lzc-deploy-params.yml")["params"]
        self.assertEqual(param["type"], "secret")
        self.assertTrue(param["default_value"].startswith("$random("))
        self.assertNotIn("INITIAL_PASSWORD_B64", self.services["worker"]["environment"])
