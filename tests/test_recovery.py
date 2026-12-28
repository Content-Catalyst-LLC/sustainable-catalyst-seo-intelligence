import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import seo_gsc
from seo_evidence import EvidenceHistory
from seo_recovery import import_sample, import_inspections, recovery_rows
from seo_studio import source_type

SITE = "https://example.test/"


class Recovery(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.file = Path(root.name) / "sample.json"
        self.ev = EvidenceHistory(SITE)
        self.sample = dict(property=SITE, issue="unindexed", failed=[SITE+"x/"], failed_total=1,
                           pending=[SITE+"a/feed/", SITE+"p/"], pending_total=20)
        self.client = Mock(property=SITE, requests=2)
        self.client.search_analytics.return_value = ([], "byPage")
        self.client.inspect.return_value = {"inspectionResult": {"indexStatusResult": {
            "googleCanonical": SITE+"other/", "verdict": "NEUTRAL", "pageFetchState": "SERVER_ERROR"}}}

    def load(self):
        self.file.write_text(json.dumps(self.sample))
        import_sample(self.ev, self.file)

    def test_counts_and_inspection_selection(self):
        self.sample["additional_examples"] = {"403": [SITE+"b/"], "unindexed": [SITE+"?s=test"]}
        self.load()
        history = self.ev.build()
        self.assertEqual(history["validation_sample"]["pending"]["unseen"], 18)
        self.assertEqual([r["url"] for r in recovery_rows(history) if r["inspect"]], [SITE+"x/", SITE+"p/"])

    def test_conflicts_and_scope(self):
        for url in (SITE+"p/", "https://elsewhere.test/"):
            self.sample["failed"] = [url]
            with self.assertRaises(ValueError):
                self.load()

    def test_exclusions_never_count_as_indexed(self):
        for reason, kind in (("Redirect error", "redirect_error"), ("Server error (5xx)", "5xx"),
                             ("Not found (404)", "404"), ("Page with redirect", "other_exclusion"),
                             ("Crawled – currently not indexed", "unindexed")):
            self.assertEqual(source_type({"Table": [{"URL": SITE}], "Chart": [{"Affected pages": 1}],
                                         "Metadata": [{"Property": "Issue", "Value": reason}]}), kind)

    def test_refuse_before_request(self):
        with self.assertRaises(seo_gsc.Refused):
            seo_gsc.collect(self.client, SITE, "a", "b", ["https://elsewhere.test/"])
        self.client.search_analytics.assert_not_called()

    def test_join_and_provenance(self):
        self.load()
        history, _ = seo_gsc.collect(self.client, SITE, "a", "b", [SITE+"x/"]*2)
        self.client.inspect.assert_called_once()
        obs = history["pages"][0]["observations"][0]
        self.assertEqual(obs["source_sha256"], next(a["source_sha256"] for a in history["artifacts"]
                                                   if a["source_file"] == "urlInspection.index.inspect"))
        self.file.write_text(json.dumps({"evidence_history": history}))
        import_inspections(self.ev, self.file)
        row = recovery_rows(self.ev.build())[0]
        self.assertFalse(row["inspect"])
        self.assertIn("canonical", row["action"])
        self.assertIn("fetch", row["action"])

    def test_sitemap_duplicate(self):
        for n in range(2):
            self.ev.add("sitemap", str(n), 0, SITE, {"sitemap_member": True})
        row, = recovery_rows(self.ev.build())
        self.assertIn("duplicate", row["action"])
        self.assertFalse(row["inspect"])
