"""Tests for skills/alster-research/scripts/swarm.py. Run: python3 -m unittest discover tests"""
import contextlib
import csv
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "skills" / "alster-research" / "scripts" / "swarm.py"
sys.dont_write_bytecode = True  # keep the skill's scripts folder free of __pycache__
_spec = importlib.util.spec_from_file_location("swarm", SCRIPT)
swarm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(swarm)

EN_DASH, EM_DASH, NBSP = "\u2013", "\u2014", "\u00a0"
LQ, RQ = "\u201c", "\u201d"

UNITS = [
    {"id": "T1-01", "track": "T1", "title": "A", "mission": "Ta reda på A.", "hyp": ["H1"]},
    {"id": "T1-02", "track": "T1", "title": "B", "mission": "Ta reda på B.", "hyp": ["H1", "H2"]},
    {"id": "T2-01", "track": "T2", "title": "C", "mission": "Ta reda på C.", "hyp": []},
]


def wj(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def cfg_for(kind="findings", **over):
    cfg = {"name": "test", "kind": kind, "models": {"research": "sonnet", "synth": "opus"},
           "budgets": {"searches_per_unit": 4, "fetches_per_unit": 4, "parallel": 2, "max_attempts": 2,
                       "min_findings": 2, "min_verified": 1, "search_cap": 200, "quote_max_words": 8},
           "hypotheses": ["H1", "H2"], "fields": {"category": {"enum": ["a", "b"]}},
           "qa": {"sample_pct": 20, "chunk_size": 4, "pass_rate": 0.8},
           "report": {"path": "out/rapport.md", "sections": ["Slutsats", "Rekommendation", "Vad vi inte vet"],
                      "max_words": 120, "strict_numbers": False}}
    cfg.update(over)
    return cfg


def src(url, read=True, quote="ett kort citat ur källan", title="Titel"):
    return {"url": url, "title": title, "published": "2026-01-01", "read": read, "quote": quote}


def finding(claim, status="VERIFIERAT", sources=None, hyps=None, category="a", detail="En detalj utan siffror."):
    return {"claim": claim, "detail": detail, "status": status,
            "sources": [src("https://example.com/a")] if sources is None else sources,
            "hypotheses": hyps or [], "implication": "Det betyder något.", "category": category}


def unit_doc(uid, findings, fetched=None, **extra):
    d = {"unit_id": uid, "summary": "Sammanfattning.", "findings": findings, "counter_evidence": [],
         "premise_breaks": [], "questions": [], "not_found": [], "searches": ["sökning"],
         "fetched": ["https://example.com/a"] if fetched is None else fetched}
    d.update(extra)
    return d


def verdict(vid, v, correction=None, read=True):
    return {"id": vid, "verdict": v, "criterion": v, "confidence": "hög",
            "sources": [src("https://example.com/v", read=read)], "finding": "Källan säger så.",
            "correction": correction, "risk": "Liten.", "question": None}


def vdoc(verdicts):
    return {"unit_id": "qa", "verdicts": verdicts, "not_found": [], "searches": [], "fetched": ["https://example.com/v"]}


def ev(field, url, read=False, quote=None):
    return {"field": field, "claim": f"Belägg för {field}.", "url": url, "read": read, "quote": quote}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "proj"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def project(self, kind="findings", units=None, **over):
        wj(self.root / "config" / "swarm.json", cfg_for(kind, **over))
        wj(self.root / "config" / "units.json", units if units is not None else UNITS)
        (self.root / "config" / "context.md").write_text("H1 Marknaden växer.\nH2 Kunderna vill ha mer.\n",
                                                         encoding="utf-8")

    def raw(self, name, data):
        p = self.root / "out" / "raw" / f"{name}.json"
        wj(p, data)
        return p

    def sw(self, *args):
        buf, code = io.StringIO(), 0
        with contextlib.redirect_stdout(buf):
            try:
                code = swarm.main(["--root", str(self.root), *args])
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 1
        return code, buf.getvalue()

    def jsonl(self, rel):
        return [json.loads(x) for x in (self.root / rel).read_text(encoding="utf-8").splitlines() if x.strip()]


class TestUnits(Base):
    def test_valid_units_pass(self):
        self.project()
        code, out = self.sw("units")
        self.assertEqual(code, 0, out)
        self.assertIn("SUMMERING: 3 enheter, 0 med fel", out)

    def test_mission_referring_to_other_unit_fails(self):
        units = [dict(UNITS[0]), dict(UNITS[1], mission="Samma lins som T1-01, men för Norge.")]
        self.project(units=units)
        code, out = self.sw("units")
        self.assertEqual(code, 1)
        self.assertIn("hänvisar till annan enhet: T1-01", out)

    def test_unknown_hypothesis_in_unit_fails(self):
        self.project(units=[dict(UNITS[0], hyp=["H9"])])
        code, out = self.sw("units")
        self.assertEqual(code, 1)
        self.assertIn("H9", out)


class TestCheckFindings(Base):
    def setUp(self):
        super().setUp()
        self.project()

    def check(self, doc):
        return self.sw("check", str(self.raw("T1-01", doc)))

    def test_valid_file_passes_with_warning(self):
        code, out = self.check(unit_doc("T1-01", [finding("Marknaden växer.")]))
        self.assertEqual(code, 0, out)
        self.assertIn("VARNING: 1 fynd, färre än min_findings 2", out)

    def test_verified_without_read_source_with_quote(self):
        doc = unit_doc("T1-01", [finding("X.", sources=[src("https://example.com/a", read=False)])])
        code, out = self.check(doc)
        self.assertEqual(code, 1)
        self.assertIn("VERIFIERAT kräver en källa med read=true", out)

    def test_read_source_missing_in_fetched(self):
        code, out = self.check(unit_doc("T1-01", [finding("X.")], fetched=[]))
        self.assertEqual(code, 1)
        self.assertIn("finns inte i fetched", out)

    def test_quote_over_word_limit(self):
        long_quote = "ett två tre fyra fem sex sju åtta nio"
        code, out = self.check(unit_doc("T1-01", [finding("X.", sources=[src("https://example.com/a", quote=long_quote)])]))
        self.assertEqual(code, 1)
        self.assertIn("citatet har 9 ord, max 8", out)

    def test_dash_in_claim_fails_but_allowed_in_quote(self):
        code, out = self.check(unit_doc("T1-01", [finding(f"Marknaden {EN_DASH} växer.")]))
        self.assertEqual(code, 1)
        self.assertIn("findings[0].claim: tankstreck", out)
        ok = finding("Marknaden växer.", sources=[src("https://example.com/a", quote=f"vi växer {EM_DASH} snabbt",
                                                      title=f"Årsrapport {EN_DASH} 2026")])
        code, out = self.check(unit_doc("T1-01", [ok]))
        self.assertEqual(code, 0, out)

    def test_unknown_hypothesis_id(self):
        code, out = self.check(unit_doc("T1-01", [finding("X.", hyps=[{"id": "H7", "effect": "stödjer"}])]))
        self.assertEqual(code, 1)
        self.assertIn("okänt hypotes-id 'H7'", out)

    def test_enum_violation_in_extra_field(self):
        code, out = self.check(unit_doc("T1-01", [finding("X.", category="z")]))
        self.assertEqual(code, 1)
        self.assertIn("fynd 1.category", out)

    def test_text_around_json_is_an_error_that_shows_where_json_starts(self):
        p = self.root / "out" / "raw" / "T1-01.json"
        body = json.dumps(unit_doc("T1-01", [finding("X.")]), ensure_ascii=False)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("Här är filen:\n```json\n" + body + "\n```\n", encoding="utf-8")
        code, out = self.sw("check", str(p))
        self.assertEqual(code, 1)
        self.assertIn("JSON börjar på rad 3, kolumn 1", out)


class TestCheckEntitiesAndVerdicts(Base):
    def test_entity_field_without_evidence(self):
        self.project("entities", units=[{"id": "nordic", "track": "N", "mission": "Kartlägg.", "hyp": []}],
                     hypotheses=[], fields={"category": {"enum": ["a", "b"]}, "api.public_docs": {"type": "bool|null"}})
        ent = {"name": "Bolag AB", "url": "https://bolag.se", "aliases": [], "category": "a",
               "api": {"public_docs": True}, "evidence": [ev("category", "https://bolag.se/om")], "unknowns": []}
        doc = {"unit_id": "nordic", "entities": [ent], "not_found": [], "searches": [], "fetched": []}
        code, out = self.sw("check", str(self.raw("nordic", doc)))
        self.assertEqual(code, 1)
        self.assertIn("api.public_docs = True saknar evidensrad", out)

    def test_delvis_without_correction(self):
        self.project("claims", units=[{"id": "T1", "track": "T1", "mission": "Verifiera spår T1.", "hyp": []}])
        wj(self.root / "config" / "claims.json", [{"id": "C01", "claim": "X.", "quote": "x"}])
        code, out = self.sw("check", str(self.raw("T1", vdoc([verdict("C01", "DELVIS")]))))
        self.assertEqual(code, 1)
        self.assertIn("DELVIS kräver correction", out)
        code, out = self.sw("check", str(self.raw("T1", vdoc([verdict("C01", "HÅLLER", read=False)]))))
        self.assertEqual(code, 1)
        self.assertIn("HÅLLER kräver en läst källa", out)


def merge_fixture(t):
    t.project()
    f1 = finding("Marknaden växer.", sources=[src("https://www.example.com/page/?utm_source=nl&id=3")],
                 hyps=[{"id": "H1", "effect": "stödjer"}])
    f2 = finding("Kunderna vill ha mer.", status="INDIKATION",
                 sources=[src("http://example.com/page?id=3&fbclid=abc", read=False)],
                 hyps=[{"id": "H2", "effect": "motsäger"}])
    f3 = finding("Vi tror att marknaden växer.", status="HYPOTES", sources=[],
                 hyps=[{"id": "H1", "effect": "stödjer"}, {"id": "H2", "effect": "stödjer"}])
    t.raw("T1-01", unit_doc("T1-01", [f1, f2], fetched=["https://example.com/page?id=3"]))
    t.raw("T1-02", unit_doc("T1-02", [f3], premise_breaks=["Kontexten säger X, källan säger Y."]))


class TestMergeFindings(Base):
    def test_ids_sources_matrix_and_omkor(self):
        merge_fixture(self)
        code, out = self.sw("merge")
        self.assertEqual(code, 0, out)
        first = (self.root / "out" / "findings.jsonl").read_text(encoding="utf-8")
        fs = self.jsonl("out/findings.jsonl")
        self.assertEqual([(f["id"], f["unit_id"]) for f in fs], [("F001", "T1-01"), ("F002", "T1-01"), ("F003", "T1-02")])
        with (self.root / "out" / "sources.csv").open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["cited_by"], rows[0]["read_any"]), ("S001", "F001 F002", "true"))
        self.assertEqual(fs[0]["source_ids"], ["S001"])
        stats = json.loads((self.root / "out" / "merge_stats.json").read_text(encoding="utf-8"))
        h1, h2 = stats["hypotheses"]["H1"], stats["hypotheses"]["H2"]
        self.assertEqual(h1["support"], 3)
        self.assertIn("KONFIRMATIONSRISK", h1["flags"])
        self.assertIn("EN KÄLLA", h1["flags"])
        self.assertEqual((h2["support"], h2["against"]), (0, 2))
        self.assertEqual(swarm.budget({}, "quote_max_words"), 15)
        self.assertNotIn("KONFIRMATIONSRISK", h2["flags"])
        self.assertIn("SVAG", h2["flags"])
        self.assertEqual(stats["omkor"], ["T1-02"])
        self.assertEqual(stats["premise_breaks"], 1)
        self.assertIn("OMKÖR (1): T1-02", out)
        gaps = (self.root / "out" / "gaps.md").read_text(encoding="utf-8")
        self.assertLess(gaps.index("Premissbrott"), gaps.index("Frågor"))
        self.assertTrue((self.root / "out" / "digests" / "T1.md").exists())
        self.assertTrue((self.root / "out" / "matrix.md").exists())
        # Stable: same input gives the same file; a rerun file never shifts existing ids.
        self.sw("merge")
        self.assertEqual(first, (self.root / "out" / "findings.jsonl").read_text(encoding="utf-8"))
        f4 = finding("Ny vinkel.", sources=[src("https://other.org/x")])
        dup = finding("Marknaden växer.", sources=[src("https://example.com/page?id=3")])
        self.raw("T1-01.r2", unit_doc("T1-01", [dup, f4], fetched=["https://other.org/x", "https://example.com/page?id=3"]))
        self.sw("merge")
        fs2 = self.jsonl("out/findings.jsonl")
        self.assertEqual([f["claim"] for f in fs2[:3]], [f["claim"] for f in fs])
        self.assertEqual((fs2[3]["id"], fs2[3]["claim"], fs2[3]["round"]), ("F004", "Ny vinkel.", 2))
        self.assertEqual(len(fs2), 4)


def entity(name, url, category, evidence, **kw):
    e = {"name": name, "url": url, "aliases": kw.pop("aliases", []), "category": category, "evidence": evidence,
         "unknowns": []}
    e.update(kw)
    return e


def edoc(uid, ents):
    return {"unit_id": uid, "entities": ents, "not_found": [], "searches": [], "fetched": []}


class TestMergeEntities(Base):
    def setUp(self):
        super().setUp()
        self.project("entities", hypotheses=[], fields={"category": {"enum": ["a", "b"]},
                                                       "employees": {"type": "number|null"}},
                     units=[{"id": "nordic", "track": "N", "mission": "Norden.", "hyp": []},
                            {"id": "dach", "track": "D", "mission": "DACH.", "hyp": []}])
        self.raw("nordic", edoc("nordic", [
            entity("Bolag AB", "https://bolag.se", "a", [ev("category", "https://bolag.se/om")], employees=None),
            entity("Alfa", "https://www.linkedin.com/company/alfa", "a", [ev("category", "https://alfa.example/x")],
                   employees=None),
            entity("Beta", "https://linkedin.com/company/beta", "b", [ev("category", "https://beta.example/x")],
                   employees=None)]))
        self.raw("dach", edoc("dach", [
            entity("Bolag", "https://www.bolag.se/om", "b", [ev("category", "https://bolag.se/de")], employees=None,
                   id="agentens-eget-id")]))

    def test_dedupe_and_conflict(self):
        code, out = self.sw("merge")
        self.assertEqual(code, 0, out)
        ents = self.jsonl("out/entities.jsonl")
        self.assertEqual([e["name"] for e in ents], ["Bolag AB", "Alfa", "Beta"])
        bolag = ents[0]
        self.assertEqual(bolag["unit_ids"], ["nordic", "dach"])
        self.assertEqual([e["id"] for e in ents], ["E001", "E002", "E003"])
        self.assertIn("Bolag", bolag["aliases"])
        self.assertEqual(bolag["category"], "a")
        self.assertEqual(bolag["unknown_share"], 0.5)
        conflicts = json.loads((self.root / "out" / "conflicts.json").read_text(encoding="utf-8"))
        self.assertEqual(len(conflicts), 1)
        c = conflicts[0]
        self.assertEqual((c["entity"], c["field"]), ("E001", "category"))
        self.assertEqual([(v["value"], v["unit_id"]) for v in c["values"]], [("a", "nordic"), ("b", "dach")])

    def test_corrections_win_exclude_and_warn(self):
        wj(self.root / "config" / "corrections.json", [
            {"match": "bolag.se", "field": "employees", "value": 120, "reason": "Intern uppgift om storlek.",
             "source": "intern uppgift, Tom, 2026-12-15"},
            {"match": "Bolag", "field": "category", "value": "b", "reason": "Rätt kategori.", "source": "Tom"},
            {"match": "Beta", "exclude": True, "reason": "fel bransch"},
            {"match": "Finns Inte AB", "field": "employees", "value": 1, "source": "Tom"}])
        code, out = self.sw("merge")
        self.assertEqual(code, 0, out)
        ents = self.jsonl("out/entities.jsonl")
        self.assertEqual([e["name"] for e in ents], ["Bolag AB", "Alfa"])
        bolag = ents[0]
        self.assertEqual((bolag["employees"], bolag["category"], bolag["unknown_share"]), (120, "b", 0.0))
        self.assertIn("intern:intern uppgift, Tom, 2026-12-15", [r["url"] for r in bolag["evidence"]])
        excluded = self.jsonl("out/excluded.jsonl")
        self.assertEqual([(e["id"], e["name"], e["excluded_reason"]) for e in excluded], [("E003", "Beta", "fel bransch")])
        with (self.root / "out" / "sources.csv").open(encoding="utf-8") as fh:
            urls = [r["url"] for r in csv.DictReader(fh)]
        self.assertIn("intern:intern uppgift, Tom, 2026-12-15", urls)
        self.assertIn("VARNING: korrigeringen 'Finns Inte AB' träffar ingen entitet", out)
        conflicts = json.loads((self.root / "out" / "conflicts.json").read_text(encoding="utf-8"))
        self.assertEqual(conflicts[0]["resolved_by"], "corrections")


def sample_fixture(t):
    t.project(fields={})
    fs = []
    for i in range(31):
        claim = f"Påstående {chr(97 + i // 26)}{chr(97 + i % 26)}."
        fs.append(finding(claim, status="INDIKATION", sources=[src(f"https://site{i % 4}.example.org/p", read=False)]))
    nums = [finding(f"Siffra {w}.", detail="Andelen var 40 procent år 2025.",
                    sources=[src("https://num.example.org/x")]) for w in ("ett", "två")]
    t.raw("T1-01", unit_doc("T1-01", nums + fs, fetched=["https://num.example.org/x"]))
    t.sw("merge")


class TestSample(Base):
    def chunks(self, rnd):
        d = self.root / "out" / "qa" / f"round{rnd}"
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("chunk_*.json"))]

    def test_deterministic_per_round_and_grouped_by_url(self):
        sample_fixture(self)
        code, out = self.sw("sample", "--round", "1")
        self.assertEqual(code, 0, out)
        r1 = self.chunks(1)
        self.sw("sample", "--round", "1")
        self.assertEqual(r1, self.chunks(1))
        ids1 = [it["id"] for c in r1 for it in c["items"]]
        self.assertIn("F001", ids1)
        self.assertIn("F002", ids1)
        self.assertEqual(len(ids1), 2 + 7)
        self.sw("sample", "--round", "2")
        ids2 = [it["id"] for c in self.chunks(2) for it in c["items"]]
        self.assertNotEqual(sorted(ids1), sorted(ids2))
        for chunks in (r1, self.chunks(2)):
            where = {}
            for c in chunks:
                self.assertLessEqual(len(c["items"]), 4)
                self.assertEqual(set(c), {"round", "chunk", "items"})
                for it in c["items"]:
                    self.assertEqual(set(it), {"id", "claim", "detail", "sources"})
                    where.setdefault(swarm.norm_url(it["sources"][0]["url"]), []).append(c["chunk"])
            for url, cs in where.items():
                if len(cs) <= 4:
                    self.assertEqual(len(set(cs)), 1, url)

    def test_priority_levels_and_cap(self):
        sample_fixture(self)
        (self.root / "out" / "r.md").write_text("Två saker [F010] och [F011].\n", encoding="utf-8")
        wj(self.root / "config" / "swarm.json",
           cfg_for(fields={}, qa={"sample_pct": 20, "chunk_size": 4, "pass_rate": 0.8, "max_items": 4}))
        code, out = self.sw("sample", "--round", "1", "--report", "out/r.md")
        self.assertEqual(code, 0, out)
        ids = sorted(it["id"] for c in self.chunks(1) for it in c["items"])
        self.assertEqual(ids, ["F001", "F002", "F010", "F011"])
        self.assertIn("rapport och valda id: 2; siffror: 2; slump 6 av 29: 0 (6 föll bort vid taket)", out)
        wj(self.root / "config" / "swarm.json",
           cfg_for(fields={}, qa={"sample_pct": 20, "chunk_size": 4, "pass_rate": 0.8, "max_items": 3}))
        code, out = self.sw("sample", "--round", "2", "--report", "out/r.md")
        ids = {it["id"] for c in self.chunks(2) for it in c["items"]}
        self.assertEqual(len(ids), 3)
        self.assertTrue({"F010", "F011"} <= ids)
        self.assertEqual(len(ids & {"F001", "F002"}), 1)
        self.assertIn("siffror: 1 (1 föll bort vid taket)", out)

    def test_refuses_to_overwrite_round_with_verdicts(self):
        sample_fixture(self)
        self.sw("sample", "--round", "1")
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json", vdoc([]))
        code, out = self.sw("sample", "--round", "1")
        self.assertEqual(code, 1)
        self.assertIn("--force", out)
        code, _ = self.sw("sample", "--round", "1", "--force")
        self.assertEqual(code, 0)


class TestVerdicts(Base):
    def test_latest_round_wins_and_ej_lasbar_not_counted(self):
        merge_fixture(self)
        self.sw("merge")
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json", vdoc([
            verdict("F001", "HÅLLER_INTE", correction="Rätt siffra är lägre."),
            verdict("F002", "EJ_LÄSBAR", read=False), verdict("F003", "HÅLLER")]))
        wj(self.root / "out" / "qa" / "round2" / "verdicts_1.json", vdoc([verdict("F001", "HÅLLER")]))
        code, out = self.sw("verdicts")
        self.assertEqual(code, 0, out)
        data = json.loads((self.root / "out" / "qa" / "verdicts.json").read_text(encoding="utf-8"))
        self.assertEqual((data["verdicts"]["F001"]["verdict"], data["verdicts"]["F001"]["round"]), ("HÅLLER", 2))
        self.assertEqual(data["pass_rate"], 1.0)
        self.assertFalse(data["below_threshold"])
        self.assertTrue((self.root / "out" / "qa" / "qa_report.md").exists())

    def test_null_threshold_and_cited_haller_inte(self):
        merge_fixture(self)
        self.sw("merge")
        wj(self.root / "config" / "swarm.json", cfg_for(qa={"sample_pct": 20, "chunk_size": 4, "pass_rate": None}))
        (self.root / "out" / "rapport.md").write_text("A [F001]. B [F003].\n", encoding="utf-8")
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json", vdoc([
            verdict("F001", "HÅLLER_INTE", correction="Fel."), verdict("F003", "HÅLLER")]))
        code, out = self.sw("verdicts")
        self.assertEqual(code, 0, out)
        self.assertIn("PASS RATE: 50 % (1 av 2)\n", out)
        self.assertNotIn("tröskel", out)
        self.assertIn("RAPPORT out/rapport.md: 1 citerade id med HÅLLER_INTE: F001", out)
        data = json.loads((self.root / "out" / "qa" / "verdicts.json").read_text(encoding="utf-8"))
        self.assertEqual((data["threshold"], data["below_threshold"], data["report_haller_inte"]), (None, False, ["F001"]))

    def test_below_threshold(self):
        merge_fixture(self)
        self.sw("merge")
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json", vdoc([
            verdict("F001", "HÅLLER_INTE", correction="Fel."), verdict("F003", "HÅLLER")]))
        code, out = self.sw("verdicts")
        self.assertIn("PASS RATE: 50 %", out)
        self.assertIn("UNDER TRÖSKEL", out)


GOOD_REPORT = """# Rapport

## Slutsats

Marknaden växer enligt källan [F001].

## Rekommendation

Vår bedömning är att marknaden växer [F003].

## Vad vi inte vet

Kundernas vilja är oklar.
"""


class TestReport(Base):
    def setUp(self):
        super().setUp()
        merge_fixture(self)
        self.sw("merge")
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json",
           vdoc([verdict("F002", "HÅLLER_INTE", correction="Kunderna vill ha mindre.")]))
        self.sw("verdicts")

    def report(self, text, *flags):
        p = self.root / "out" / "test.md"
        p.write_text(text, encoding="utf-8")
        return self.sw("report", str(p), *flags)

    def test_good_report_passes(self):
        code, out = self.report(GOOD_REPORT)
        self.assertEqual(code, 0, out)

    def test_unknown_id(self):
        code, out = self.report(GOOD_REPORT.replace("[F001]", "[F001, F099]"))
        self.assertEqual(code, 1)
        self.assertIn("okänt id F099", out)

    def test_cited_id_with_haller_inte(self):
        code, out = self.report(GOOD_REPORT.replace("oklar.", "oklar men de vill ha mer [F002]."))
        self.assertEqual(code, 1)
        self.assertIn("F002 har HÅLLER_INTE", out)

    def test_missing_and_misordered_sections(self):
        code, out = self.report(GOOD_REPORT.split("## Vad vi inte vet")[0])
        self.assertEqual(code, 1)
        self.assertIn("sektionen 'Vad vi inte vet' saknas", out)
        swapped = "# R\n\n## Rekommendation\n\nA.\n\n## Slutsats\n\nB.\n\n## Vad vi inte vet\n\nC.\n"
        code, out = self.report(swapped)
        self.assertIn("fel ordning", out)

    def test_word_limit(self):
        code, out = self.report(GOOD_REPORT + "\n" + "ord " * 150 + "\n")
        self.assertEqual(code, 1)
        self.assertIn("max 120", out)

    def test_client_version_with_internal_id_left(self):
        code, out = self.report(GOOD_REPORT, "--client")
        self.assertEqual(code, 1)
        self.assertIn("interna id kvar i kundversionen: F001", out)
        clean = GOOD_REPORT.replace(" [F001]", "").replace(" [F003]", "")
        code, out = self.report(clean, "--client")
        self.assertEqual(code, 0, out)

    def test_dash_and_uncited_number_and_hypotes_as_fact(self):
        text = GOOD_REPORT.replace("Vår bedömning är att marknaden växer [F003].", "Marknaden växer [F003].")
        text = text.replace("oklar.", f"oklar {EN_DASH} 40 procent svarar inte.")
        code, out = self.report(text)
        self.assertEqual(code, 1)
        self.assertIn("tankstreck", out)
        self.assertIn("siffra utan citat", out)
        self.assertIn("citerar HYPOTES som fakta", out)


class TestClaimsAndQuotes(Base):
    def test_claim_quote_missing_from_source(self):
        self.project("claims", units=[{"id": "T1", "track": "T1", "mission": "Verifiera spår T1.", "hyp": []}])
        wj(self.root / "config" / "claims.json", [
            {"id": "C01", "claim": "Vi har 40 procent.", "track": "T1", "quote": "Vi har 40 procent av marknaden"},
            {"id": "C02", "claim": "Kunderna älskar oss.", "track": "T1", "quote": "Kunderna älskar oss"}])
        (self.root / "input").mkdir()
        (self.root / "input" / "a.md").write_text(f"Enligt oss: Vi har 40{NBSP}procent av marknaden. Mer.",
                                                  encoding="utf-8")
        code, out = self.sw("claims", "--source", "input/a.md")
        self.assertEqual(code, 1)
        self.assertIn("SAKNAS C02", out)
        self.assertNotIn("SAKNAS C01", out)

    def test_corpus_quotes(self):
        self.project("corpus", fields={})
        cdir = self.root / "corpus"
        wj(cdir / "index.json", {"https://example.com/a": "a.txt"})
        (cdir / "a.txt").write_text(f"Vd:n säger att {LQ}vi växer snabbt{RQ} och{NBSP}mer än väntat.", encoding="utf-8")
        good = finding("Bolaget växer.", sources=[src("https://www.example.com/a/", quote='att "vi växer snabbt" och mer')])
        self.raw("T1-01", unit_doc("T1-01", [good], fetched=["https://example.com/a"]))
        code, out = self.sw("quotes", "--corpus", "corpus")
        self.assertEqual(code, 0, out)
        self.assertIn("1 ordagranna, 0 missar", out)
        bad = finding("Bolaget växer.", sources=[src("https://example.com/a", quote='att "vi växer långsamt" och mer')])
        self.raw("T1-01", unit_doc("T1-01", [good, bad], fetched=["https://example.com/a"]))
        code, out = self.sw("quotes", "--corpus", "corpus")
        self.assertEqual(code, 1)
        self.assertIn("MISS", out)


class TestStatusPendingEstimate(Base):
    def test_given_up_after_max_attempts(self):
        self.project()
        self.raw("T1-01", unit_doc("T1-01", [finding("X.")]))
        self.assertEqual(self.sw("mark", "T1-02,T2-01")[0], 0)
        self.assertEqual(self.sw("mark", "T1-02")[0], 0)
        code, out = self.sw("pending")
        self.assertIn("PENDING (1): T2-01", out)
        self.assertIn("GIVEN_UP (1): T1-02", out)
        code, out = self.sw("status")
        self.assertIn("T1-02      GIVEN_UP", out)
        self.assertIn("SUMMERING: 1 ok, 0 ogiltiga, 1 saknas, 1 GIVEN_UP", out)
        self.assertEqual(self.sw("mark", "T9-99")[0], 1)

    def test_estimate_without_pilot_or_flags_shows_format(self):
        self.project()
        code, out = self.sw("estimate", "--units", "10", "--tokens-per-unit", "1000")
        self.assertEqual(code, 1)
        self.assertIn('[{"unit": "T1-01", "tokens"', out)
        self.assertIn("--minutes-per-unit", out)

    def test_estimate_warns_over_search_cap(self):
        self.project()
        code, out = self.sw("estimate", "--units", "40", "--tokens-per-unit", "100000", "--minutes-per-unit", "10",
                            "--searches-per-unit", "12")
        self.assertEqual(code, 0, out)
        self.assertIn("CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION", out)
        self.assertIn("högst 4", out)
        self.assertIn("priser saknas", out)
        wj(self.root / "out" / "pilot.json", [{"unit": "a", "tokens": 1000, "minutes": 5, "searches": 2},
                                              {"unit": "b", "tokens": 3000, "minutes": 9, "searches": 4}])
        code, out = self.sw("estimate", "--units", "4")
        self.assertEqual(code, 0, out)
        self.assertIn("pilot: 2 enheter i out/pilot.json", out)
        self.assertNotIn("VARNING", out)
        self.assertIn("Vågor: 2", out)
        self.assertIn("2 vågor x 9 min (p90) + 20 min QA och syntes = 38 min", out)


class TestScore(Base):
    def setUp(self):
        super().setUp()
        self.project("entities", hypotheses=[], units=[{"id": "nordic", "track": "N", "mission": "Norden.", "hyp": []}],
                     fields={"category": {"enum": ["direkt", "annat"]}, "api.public_docs": {"type": "bool|null"},
                             "employees": {"type": "number|null"}})
        self.raw("nordic", edoc("nordic", [
            entity("Bolag AB", "https://bolag.se", "direkt", [ev("category", "https://bolag.se/a"),
                   ev("api.public_docs", "https://bolag.se/api"), ev("employees", "https://bolag.se/om")],
                   api={"public_docs": True}, employees=120),
            entity("Gamma", "https://gamma.se", "annat", [ev("category", "https://gamma.se/a"),
                   ev("employees", "https://gamma.se/om")], api={"public_docs": None}, employees=10),
            entity("Delta", "https://delta.se", "direkt", [ev("category", "https://delta.se/a"),
                   ev("api.public_docs", "https://delta.se/api")], api={"public_docs": True}, employees=None)]))
        self.sw("merge")
        wj(self.root / "config" / "weights.json", {
            "rules": [{"name": "public_api", "field": "api.public_docs", "op": "true", "points": 3},
                      {"name": "big", "field": "employees", "op": "gte", "value": 50, "points": 2}],
            "shortlist": {"size": 1, "min_points": 0, "always_include": ["Gamma"]}})

    def shortlist(self):
        return json.loads((self.root / "out" / "shortlist.json").read_text(encoding="utf-8"))

    def test_prelim_and_final(self):
        code, out = self.sw("score")
        self.assertEqual(code, 0, out)
        scores = {r["id"]: r for r in self.jsonl("out/scores.jsonl")}
        self.assertEqual((scores["E001"]["score"], scores["E003"]["score"], scores["E002"]["score"]), (100, 60, 0))
        self.assertEqual(scores["E002"]["unknown_share"], 0.5)
        sl = self.shortlist()
        self.assertEqual((sl["stage"], [e["id"] for e in sl["entries"]]), ("prelim", ["E001", "E002"]))
        self.assertIn("ALWAYS_INCLUDE UTAN VERIFIERING: Gamma (E002)", out)
        wj(self.root / "out" / "qa" / "round1" / "verdicts_1.json", vdoc([
            verdict("E001:api.public_docs", "HÅLLER_INTE", correction="Inget öppet API.")]))
        code, out = self.sw("check", str(self.root / "out" / "qa" / "round1" / "verdicts_1.json"))
        self.assertEqual(code, 0, out)
        self.sw("verdicts")
        code, out = self.sw("score", "--final")
        self.assertEqual(code, 0, out)
        sl = self.shortlist()
        self.assertEqual((sl["stage"], [e["id"] for e in sl["entries"]]), ("final", ["E001", "E002"]))
        final = {r["id"]: r for r in self.jsonl("out/scores.jsonl")}
        self.assertEqual((final["E001"]["points"], final["E001"]["score"]), (2, 40))
        self.assertEqual(final["E001"]["nulled_by_qa"], ["api.public_docs"])
        self.assertGreater(final["E003"]["points"], final["E001"]["points"])  # Delta outranks but cannot slide in

    def test_rule_on_undeclared_field_fails(self):
        wj(self.root / "config" / "weights.json", {"rules": [{"name": "x", "field": "revenue", "op": "notnull",
                                                              "points": 1}]})
        code, out = self.sw("score")
        self.assertEqual(code, 1)
        self.assertIn("revenue", out)


class TestInit(Base):
    def fake_skill(self):
        skill = self.tmp / "skill"
        (skill / "scripts").mkdir(parents=True)
        shutil.copyfile(SCRIPT, skill / "scripts" / "swarm.py")
        tpl = skill / "templates"
        (tpl / "agents").mkdir(parents=True)
        (tpl / "CLAUDE.md").write_text("# {{NAME}}\n\nDatum {{DATE}}, typ {{KIND}}.\n", encoding="utf-8")
        (tpl / "LOGG.md").write_text("# Logg {{NAME}}\n", encoding="utf-8")
        (tpl / "gitignore").write_text("out/\n", encoding="utf-8")
        (tpl / "agents" / "researcher.md").write_text("Roll för {{NAME}}.\n", encoding="utf-8")
        wj(tpl / "config" / "units.json", [{"id": "T1-01", "track": "T1", "mission": "Ta reda på A.", "hyp": []}])
        (tpl / "config" / "context.md").write_text("Premisser.\n", encoding="utf-8")
        for kind in swarm.KINDS:
            wj(tpl / "config" / f"swarm.{kind}.json", {"name": "{{NAME}}", "kind": "{{KIND}}", "date": "{{DATE}}",
                                                       "hypotheses": []})
        wj(tpl / "config" / "claims.json", [{"id": "C01", "claim": "X.", "track": "T1", "quote": "x"}])
        wj(tpl / "config" / "weights.json", {"rules": [], "shortlist": {}})
        wj(tpl / "config" / "units.entities.json", [{"id": "N-01", "track": "N", "mission": "Norden.", "hyp": []}])
        return skill / "scripts" / "swarm.py"

    def run_script(self, script, *args, cwd=None):
        r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, cwd=cwd)
        return r.returncode, r.stdout + r.stderr

    def test_copies_replaces_and_never_overwrites(self):
        script = self.fake_skill()
        proj = self.tmp / "kund-swarm"
        code, out = self.run_script(script, "init", str(proj), "--kind", "claims", "--name", "kund-amne")
        self.assertEqual(code, 0, out)
        claude = (proj / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(claude, f"# kund-amne\n\nDatum {date.today().isoformat()}, typ claims.\n")
        cfg = json.loads((proj / "config" / "swarm.json").read_text(encoding="utf-8"))
        self.assertEqual((cfg["name"], cfg["kind"]), ("kund-amne", "claims"))
        for rel in (".gitignore", "LOGG.md", "config/claims.json", "config/units.json", "agents/researcher.md",
                    "scripts/swarm.py"):
            self.assertTrue((proj / rel).is_file(), rel)
        self.assertEqual((proj / "scripts" / "swarm.py").read_bytes(), SCRIPT.read_bytes())
        self.assertTrue((proj / "input").is_dir() and (proj / "out" / "raw").is_dir())
        self.assertFalse((proj / "config" / "weights.json").exists())
        code, out = self.run_script(script, "init", str(self.tmp / "ent"), "--kind", "entities", "--name", "e")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.tmp / "ent" / "config" / "weights.json").is_file())
        self.assertEqual(json.loads((self.tmp / "ent" / "config" / "units.json").read_text(encoding="utf-8"))[0]["id"],
                         "N-01")
        self.assertEqual(json.loads((proj / "config" / "units.json").read_text(encoding="utf-8"))[0]["id"], "T1-01")
        self.assertFalse((self.tmp / "ent" / "config" / "claims.json").exists())
        (proj / "CLAUDE.md").write_text("egen text\n", encoding="utf-8")
        code, out = self.run_script(script, "init", str(proj), "--kind", "claims", "--name", "annat")
        self.assertIn("HOPPADE ÖVER CLAUDE.md", out)
        self.assertEqual((proj / "CLAUDE.md").read_text(encoding="utf-8"), "egen text\n")
        local = proj / "scripts" / "swarm.py"
        for cmd in ("units", "status", "pending"):
            code, out = self.run_script(local, cmd, cwd=str(self.tmp))
            self.assertEqual(code, 0, f"{cmd}: {out}")
        code, out = self.run_script(local, "init", str(self.tmp / "x"), "--kind", "findings", "--name", "x")
        self.assertEqual(code, 1)
        self.assertIn("scripts-mapp", out)


if __name__ == "__main__":
    unittest.main()


class TestNormUrl(unittest.TestCase):
    def test_double_slash_scheme_www_and_tracking(self):
        self.assertEqual(swarm.norm_url("https://www.bolag.se//api/?utm_source=x"), swarm.norm_url("http://bolag.se/api"))

