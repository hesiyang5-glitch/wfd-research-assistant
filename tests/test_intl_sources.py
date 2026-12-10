"""D-097: non-U.S. cases — source types by address, no U.S.-only queries, local place name, no junk keyword queries
from copies of one paper. Offline, no network. Run:  python -m tests.test_intl_sources"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("WFD_DATA_DIR", tempfile.mkdtemp(prefix="wfd-intl-"))

from app import research  # noqa: E402
from app.ingest import classify_source  # noqa: E402
from app.search import expansion as ex  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else f" — {detail}"))


def main():
    print("[1] source types by address")
    cases = {
        # case #79 (Germany) — were media / government
        "https://kreis-ahrweiler.de/wp-content/uploads/2023/07/x.pdf": "government",
        "https://dokumente.landtag.rlp.de/landtag/vorlagen/1-67-18.pdf": "legislative",
        "https://www.landkreistag.de/images/stories/x.pdf": "government",
        "https://european-flood.emergency.copernicus.eu/sites/x.pdf": "government",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9651886/": "academic",
        "https://pubmed.ncbi.nlm.nih.gov/38193912/": "academic",
        "https://par.nsf.gov/servlets/purl/10421813": "academic",
        "https://nhess.copernicus.org/articles/23/973/2023/": "academic",
        "https://egusphere.copernicus.org/preprints/2024/x/": "academic",
        "https://www.mdpi.com/2071-1050/15/2/1407": "academic",
        "https://www.geographie.uni-bonn.de/de/forschung/x": "academic",
        "https://gfzpublic.gfz.de/pubman/x": "academic",
        "https://cyberleninka.ru/article/n/x": "academic",
        # other countries
        "https://www.gov.uk/government/publications/x": "government",
        "https://www.dwd.de/DE/x": "government",
        "https://www.bbk.bund.de/x": "government",
        "https://www.interieur.gouv.fr/x": "government",
        "https://www.bundestag.de/x": "legislative",
        "https://www.tagesschau.de/inland/x": "media",
        "https://www.swr.de/swraktuell/x": "media",
        "https://www.lemonde.fr/x": "media",
        "https://www.ucl.ac.uk/x": "academic",
        # unchanged U.S. behaviour
        "https://www.smcgov.org/ceo/news/x": "government",
        "https://berkeleyca.gov/sites/x.pdf": "government",
        "https://www.weather.gov/x": "government",
        "https://www.cbsnews.com/sanfrancisco/news/x": "media",
        "https://www.fcc.gov/document/public-notice-x": "regulatory",
        "https://news.ycombinator.com/item?id=1": "other",
        "https://sanmateo.courts.ca.gov/x.pdf": "legal",
    }
    for u, want in cases.items():
        got = classify_source(u, "", "")
        check(f"{want:<11} {u[:70]}", got == want, got)

    print("[2] U.S.-only query templates skipped for non-U.S. cases")
    de = {"name": "Ahr valley disaster flood", "location": "germany Ahr valley", "date_text": "july 15 2021"}
    us = {"name": "Marshall Fire", "location": "Boulder County, CO", "date_text": "2021-12-30"}
    pd = [p for p, _ in research.initial_templates(de)]
    pu = [p for p, _ in research.initial_templates(us)]
    check("Germany: no '.gov' and no WEA/EAS template", not set(pd) & research.US_ONLY_TEMPLATES, pd)
    check("Germany: the other templates stay", len(pd) == len(research.INITIAL_TEMPLATES) - 2)
    check("U.S. case unchanged", pu == [p for p, _ in research.INITIAL_TEMPLATES])

    print("[3] local place name in local-language queries")
    check("Ahr valley → Ahrtal (German)", ex.local_place("Ahr valley", "de") == "Ahrtal")
    check("Geul valley → Geuldal (Dutch)", ex.local_place("Geul valley", "nl") == "Geuldal")
    check("no rule → unchanged (French)", ex.local_place("Vésubie valley", "fr") == "Vésubie valley")
    check("no 'valley' → unchanged", ex.local_place("Valencia", "de") == "Valencia")
    qs = ex.localized_templates(de, ex.detect_country(de["location"]), "2021")
    lang_q = [q for p, q in qs if p.startswith("local language")]
    check("German queries say 'Ahrtal'", lang_q and all("Ahrtal" in q and "valley" not in q for q in lang_q), lang_q)
    check("English official-domain query keeps the English place", any("Ahr valley" in q for p, q in qs if p == "local: official reports"))

    print("[4] keyword discovery: copies of one paper count once")
    terms = research.case_terms({**de, "aliases": ""})

    def r(title, url):
        return {"title": title, "url": url, "snippet": "", "identity_score": 0.9}
    paper = [r("Adaptation after Extreme Flooding Events: Moving or Staying? The Case of the Ahr Valley", "https://www.mdpi.com/x"),
             r("(PDF) Adaptation after Extreme Flooding Events: Moving or Staying? The Case of the Ahr Valley", "https://www.researchgate.net/x"),
             r("Adaptation after Extreme Flooding Events Moving or Staying - Sustainability", "https://scholar.archive.org/x")]
    kw = [k["term"].lower() for k in ex.discover_keywords(paper, terms)]
    check("one paper on 3 websites gives no keyword", not kw, kw)
    distinct = [r("Ahrtal: Chronik der Flutnacht", "https://www.swr.de/a"),
                r("Ahrtal ein Jahr nach der Flut", "https://www.tagesschau.de/b"),
                r("Warnung im Ahrtal kam zu spät", "https://www.spiegel.de/c")]
    kw2 = ex.discover_keywords(paper + distinct, terms)
    check("a local name in different articles is still found, as an alias", any(k["term"] == "Ahrtal" and k["anchored"] for k in kw2), kw2)
    snip = [{"title": "Flood report", "url": "https://a.example/x", "snippet": "Kreis Ahrweiler warned late", "identity_score": 0.9},
            {"title": "Flood report", "url": "https://b.example/y", "snippet": "Kreis Ahrweiler evacuation", "identity_score": 0.9}]
    check("results with snippets still count per website (unchanged)",
          any(k["term"] == "Kreis Ahrweiler" for k in ex.discover_keywords(snip, terms)), ex.discover_keywords(snip, terms))

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        raise SystemExit("FAILED: " + "; ".join(FAIL))


if __name__ == "__main__":
    main()
