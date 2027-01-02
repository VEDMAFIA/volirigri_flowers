import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.build_static_site import build

BASE_DIR = Path(__file__).resolve().parent.parent


class StaticSiteBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = Path(tempfile.mkdtemp(prefix="static-site-test-"))
        cls.out = cls.temp_dir / "_site"
        cls.base_url = "https://example-user.github.io/example-repo/"
        cls.stats = build(cls.out, cls.base_url, "example-user/example-repo")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.temp_dir, ignore_errors=True)

    def test_build_counts_and_catalog_json(self):
        self.assertEqual(self.stats["varieties"], 90)
        self.assertEqual(self.stats["photos"], 205)
        self.assertTrue((self.out / ".nojekyll").is_file())
        self.assertTrue((self.out / "admin" / "index.html").is_file())
        self.assertTrue((self.out / "my-list" / "index.html").is_file())
        self.assertTrue((self.out / "sitemap.xml").is_file())

        catalog = json.loads((self.out / "data" / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(catalog["varieties"]), 90)
        self.assertEqual(sum(len(v["photos"]) for v in catalog["varieties"]), 205)
        self.assertEqual(catalog["settings"]["site_name"], "volirigri_flowers")
        for v in catalog["varieties"]:
            self.assertTrue(v["url"].startswith("/example-repo/sort/"))
            self.assertTrue(v["cover"]["card"].startswith("/example-repo/assets/img/"))
            self.assertTrue((self.out / v["cover"]["card"].removeprefix("/example-repo/")).is_file())

    def test_rendered_pages_have_base_and_assets(self):
        index = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<base href="/example-repo/">', index)
        self.assertEqual(index.count('data-variety-card='), 90)
        self.assertIn('img/brand-logo.png', index)
        self.assertTrue((self.out / "assets" / "img" / "brand-logo.png").is_file())
        self.assertTrue((self.out / "assets" / "favicon.png").is_file())
        self.assertNotIn('href="/static/', index)
        self.assertIn('href="https://www.instagram.com/', index)

        catalog_data = json.loads((self.out / "data" / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog_data["settings"]["instagram_url"], "https://www.instagram.com/volirigri_flowers")
        self.assertEqual(sum(1 for v in catalog_data["varieties"] if not v["description"]), 23)
        four_para = [v for v in catalog_data["varieties"] if v["description"] and v["description"].count("\n\n") + 1 == 4]
        self.assertEqual(len(four_para), 51)
        lia = next(v for v in catalog_data["varieties"] if v["slug"] == "lia-fiesta")
        self.assertEqual(lia["catalog_number"], "128")
        self.assertEqual(len(lia["photos"]), 1)
        andreas = next(v for v in catalog_data["varieties"] if v["slug"] == "andreas-rosebud")
        self.assertEqual(andreas["catalog_number"], "(4)")
        sort_dirs = [p for p in (self.out / "sort").iterdir() if p.is_dir()]
        self.assertEqual(len(sort_dirs), 90)
        hidden_blocks = sum(
            "data-description-block hidden" in (p / "index.html").read_text(encoding="utf-8")
            for p in sort_dirs
        )
        self.assertEqual(hidden_blocks, 23)
        sample = (sort_dirs[0] / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="variety-detail"', sample)
        self.assertIn('<base href="/example-repo/">', sample)

        admin = (self.out / "admin" / "index.html").read_text(encoding="utf-8")
        self.assertIn("data-st-app", admin)
        self.assertIn("js/admin-static.js", admin)
        self.assertIn('data-repo="example-user/example-repo"', admin)


if __name__ == "__main__":
    unittest.main()
