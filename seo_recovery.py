"""Read-only reconciliation for SC-SEO-02. Never submit or restart a validation."""
import json
from urllib.parse import urlsplit

from seo_evidence import SCHEMA, source_bytes
from seo_siteone import url_key


def import_sample(evidence, path):
    raw = source_bytes(path)
    sample = json.loads(raw)
    if sample.get("property") != evidence.scope or sample.get("issue") != "unindexed":
        raise ValueError("Expected crawled-not-indexed sample for the current origin")
    digest = evidence.artifact("gsc_export", path, raw)
    counts, seen = {}, set()
    for state in ("failed", "pending"):
        urls, total = sample[state], sample[state + "_total"]
        if not isinstance(urls, list) or type(total) is not int or total < len(urls):
            raise ValueError("Invalid validation sample counts")
        counts[state] = {"reported": total, "observed": len(urls), "unseen": total - len(urls)}
        for url in urls:
            if not url_key(url, evidence.scope) or url in seen or not url.startswith(evidence.scope) or "#" in url:
                raise ValueError("Duplicate or out-of-scope validation URL")
            seen.add(url)
            evidence.add("gsc_export", digest, len(seen), url,
                         {"export_classification": "unindexed", "validation_sample": state})
    # Issue drilldowns can reveal more URLs than the validation table.
    # Keep their provenance distinct and never infer a validation verdict.
    for kind, urls in sample.get("additional_examples", {}).items():
        if kind not in {"unindexed", "403", "5xx", "redirect_error", "404"} or not isinstance(urls, list):
            raise ValueError("Unsupported issue group")
        for url in urls:
            if not url_key(url, evidence.scope) or url in seen or not url.startswith(evidence.scope) or "#" in url:
                raise ValueError("Duplicate or out-of-scope issue URL")
            seen.add(url)
            evidence.add("gsc_export", digest, len(seen), url,
                         {"export_classification": kind, "issue_example": True})
    evidence.extensions["validation_sample"] = counts


def import_inspections(evidence, path):
    """Join one bounded connector capture. Retain the input file as the source artifact."""
    raw = source_bytes(path)
    history = json.loads(raw)["evidence_history"]
    if history["schema_version"] != SCHEMA or history["property_scope"] != evidence.scope:
        raise ValueError("Wrong connector schema or origin")
    digest = evidence.artifact("gsc_api", path, raw)
    seen = set()
    for page in history["pages"]:
        for row in page["observations"]:
            if row["source_kind"] != "gsc_api" or "verdict" not in row["facts"]:
                continue
            url = page["url"]
            if (url_key(url, evidence.scope) != url or url != row["comparison_key"]
                    or url != row["original_url"] or url in seen):
                raise ValueError("Invalid or duplicate inspection")
            seen.add(url)
            evidence.add("gsc_api", digest, len(seen), url, row["facts"], row["source_time_raw"])
    if not seen:
        raise ValueError("No inspections in connector capture")


def recovery_rows(history):
    rows = []
    for page in history["pages"]:
        obs = page["observations"]
        url = page["url"]
        states = {o["facts"].get("validation_sample") or o["facts"]["export_classification"]
                  for o in obs if o["source_kind"] == "gsc_export" and "export_classification" in o["facts"]}
        maps = [o for o in obs if o["source_kind"] == "sitemap"]
        inspections = [o["facts"] for o in obs if o["source_kind"] == "gsc_api" and "verdict" in o["facts"]]
        if not (states - {"indexed"} or inspections or len(maps) > 1):
            continue
        facts = inspections[-1] if inspections else {}
        parts = urlsplit(url)
        ancillary = (parts.path.rstrip("/").endswith("/feed") or parts.path.startswith("/wp-json/")
                     or "rest_route=" in parts.query)
        variant = bool(parts.query or "*" in parts.path or "//" in parts.path
                       or parts.path.lower().endswith((".pdf", ".xml", ".css", ".js", ".png", ".jpg")))
        actions = []
        if len(maps) > 1:
            actions.append("Compare duplicate sitemap locations and modification dates")
        if states & {"403", "5xx", "redirect_error"}:
            actions.append("Compare access and redirect logs with Google crawl dates")
        if states & {"404", "other_exclusion"}:
            actions.append("Check exclusion intent and inbound links")
        if ancillary:
            actions.append("Confirm feed or API intent")
        elif variant:
            actions.append("Review variant or asset against the intended canonical page")
        if "indexed" in states and len(states) > 1:
            actions.append("Reconcile conflicting exports by observation date")
        if facts.get("page_fetch_state") not in (None, "SUCCESSFUL", "PAGE_FETCH_STATE_UNSPECIFIED"):
            actions.append("Review Google fetch result against server logs")
        if facts.get("robots_txt_state") == "DISALLOWED" or (facts.get("indexing_state") or "").startswith("BLOCKED"):
            actions.append("Check robots and noindex intent")
        if facts.get("google_canonical") and facts["google_canonical"] != url:
            actions.append("Compare Google canonical with declared URL and internal links")
        if not maps and not ancillary and not variant and states.intersection({"unindexed", "failed", "pending"}):
            actions.append("Check eligibility and coverage of supplied sitemap files")
        actions.extend(f["action"] for f in page["findings"] if "origin" not in f)
        if not actions and facts.get("verdict") == "PASS" and not states - {"indexed"}:
            continue
        if not actions:
            actions.append("Compare inspection dates" if facts.get("verdict") == "PASS" else
                           "Review indexed version, internal links and distinct content")
        rows.append(dict(url=url, state=",".join(sorted(states)) or "unclassified",
                         sitemap=len(maps), inspection=facts.get("coverage_state") or "unknown",
                         action=" | ".join(dict.fromkeys(actions)),
                         observations=" ".join(o["observation_id"] for o in obs),
                         inspect=bool(states & {"pending", "failed", "unindexed"}) and not (
                             ancillary or inspections or variant or parts.fragment)))
    return sorted(rows, key=lambda r: ("failed" not in r["state"], r["sitemap"] != 0, r["url"]))
