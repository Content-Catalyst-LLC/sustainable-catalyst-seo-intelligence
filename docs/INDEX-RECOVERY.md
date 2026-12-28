# SC-SEO-02 indexing recovery

## Ownership audit • December 2026

SC-SEO-02 owns evidence, reconciliation, operator review and recovery reporting. Keep delivery in the systems that own the routes.

| Boundary | Implementation | Verification |
| --- | --- | --- |
| Historical data | seo_studio.py, seo_baseline.py, seo_evidence.py, seo_siteone.py, scripts/reconcile_sitemaps.py | Imports, historical HTTP checks, sitewide audit, local captures and leaf sitemaps |
| Observation | scripts/bounded_public_crawl.py, seo_gsc.py | Separate opt-in collectors. No network request during reconciliation. API credentials and daily scheduling are outside this release. |
| Triage | seo_recovery.py, seo_recommendations.py, seo_store.py | Same observation IDs, append-only runs, explicit human review |
| Operator interface | seo_studio_server.py, studio/, seo_studio_export.py | Authenticated read-only service and spreadsheet export. Workspace #85 and #86 supply session support. See SEO-STUDIO.md for deployment gates. |
| WordPress | remediation/wordpress/sc-seo-01, Rank Math and Redirection | Keep canonical, sitemap, redirect and KB eligibility controls with their owners. Confirm deployed plugins before applying any changeset. |
| Content | seo_publications.py, Library #27, Engagement #44 | Review internal links in context. Preserve publication and editorial state. |
| Status handling | Site Intelligence #10 | Check historical error examples against the responsible route and timestamped server logs. Never infer a current response from an old export. |

Merged source, successful staging rehearsal and public activation are separate milestones. The original research roadmap remains historical. No new SEO service or second sitemap provider is needed.

## Private replay

Keep all inputs and outputs outside source control. Supply a UTF-8 JSON object scoped to the origin. Use the failed and pending tabs of the same crawled-not-indexed validation. Add only disjoint examples from coverage reports. Do not label extra coverage examples as pending. Example with synthetic URLs

```json
{"property":"https://example.test/","issue":"unindexed",
 "failed_total":1,"failed":["https://example.test/a/"],
 "pending_total":30,"pending":["https://example.test/b/"],
 "additional_examples":{"unindexed":["https://example.test/c/"],"403":["https://example.test/d/"]}}
```

Other supported additional groups are 5xx, redirect_error and 404. Save each leaf sitemap from the same snapshot as a separate file. Use a new output directory per run.

```sh
umask 077
python3 seo_studio.py --input-dir "$PRIVATE/exports" --property https://example.test/ \
  --validation-sample "$PRIVATE/sample.json" --sitemap-xml "$PRIVATE/first.xml" \
  --sitemap-xml "$PRIVATE/second.xml" --output-dir "$PRIVATE/run1"
python3 seo_store.py --db "$PRIVATE/evidence.db" --kind verification --label run1 \
  --history "$PRIVATE/run1/seo-summary.json" --with-recommendations
```

Inspect seo-recovery.csv and the Studio recommendations. Sitemap counts refer only to supplied files. A missing entry requires an eligibility check. For duplicates compare lastmod across files, check cache freshness and recheck all leaves together. Save both snapshots. The disappearance of a duplicate does not establish Google recovery.

seo-inspect.txt contains candidates only. Review before using the read-only connector, select a bounded subset and account for other quota users. Pass its output to a subsequent replay with --inspection-history. Use a fresh capture for each comparison. Historical records and Google-selected canonicals may lag. A successful HTTP response does not establish indexing. Leave running validations untouched. No revalidation, submission, cache changes, publishing or redirects are performed by these commands.
