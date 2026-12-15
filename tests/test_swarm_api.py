"""Offline tests for skills/alster-research/scripts/swarm_api.py. No network, no API calls.
Run: python3 -m unittest discover tests"""
import asyncio
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "skills" / "alster-research" / "scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))

try:  # the runner imports anthropic lazily; a stub is enough for these tests
    import anthropic  # noqa: F401
except ImportError:
    stub = types.ModuleType("anthropic")
    for name in ("BadRequestError", "APITimeoutError", "APIConnectionError", "APIStatusError"):
        setattr(stub, name, type(name, (Exception,), {}))
    sys.modules["anthropic"] = stub

_spec = importlib.util.spec_from_file_location("swarm_api", SCRIPTS / "swarm_api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)
swarm = api.swarm


class Block:
    """Looks like an SDK content block: attribute access plus model_dump."""

    def __init__(self, **kw):
        self.__dict__["_d"] = kw

    def __getattr__(self, k):
        try:
            return self._d[k]
        except KeyError:
            raise AttributeError(k)

    def model_dump(self, mode="json"):
        return json.loads(json.dumps(self._d))


PAGE = "Rapporten visar att marknaden växte med 42 procent under 2025 enligt bolagets egna siffror."


def blocks():
    return [
        Block(type="server_tool_use", name="web_search", input={"query": "marknad tillväxt 2025"}),
        Block(type="web_search_tool_result", content=[{"type": "web_search_result", "url": "https://a.se/sok",
                                                       "title": "A", "encrypted_content": "zzz"}]),
        Block(type="web_fetch_tool_result", content={"type": "web_fetch_result", "url": "https://www.b.se/rapport/",
                                                     "content": {"type": "document", "source": {"type": "text", "data": "x", "media_type": "text/plain"},
                                                                 "title": "B"}}),
        Block(type="code_execution_tool_result", content={"stdout": PAGE}),
        Block(type="web_fetch_tool_result", content={"type": "web_fetch_result", "url": "https://c.se/arsredovisning.pdf",
                                                     "content": {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "JVBER"}}}),
    ]


def src(url, quote="", read=True):
    return {"url": url, "title": "T", "published": None, "read": read, "quote": quote}


class TestEvidenceAndGrounding(unittest.TestCase):
    def setUp(self):
        self.ev = api.evidence(blocks())

    def test_evidence(self):
        self.assertEqual(self.ev["queries"], ["marknad tillväxt 2025"])
        self.assertIn(swarm.norm_url("https://b.se/rapport"), self.ev["fetched_n"])
        self.assertIn(swarm.norm_url("https://a.se/sok"), self.ev["seen_n"])
        self.assertNotIn(swarm.norm_url("https://a.se/sok"), self.ev["fetched_n"])
        self.assertIn(swarm.norm_url("https://c.se/arsredovisning.pdf"), self.ev["opaque_n"])
        self.assertNotIn("jvber", self.ev["hay"])  # base64 payloads are skipped

    def test_findings(self):
        data = {"unit_id": "T1-01", "findings": [
            {"claim": "Bekräftad.", "status": "VERIFIERAT", "sources": [src("https://b.se/rapport", "marknaden växte med 42 procent")]},
            {"claim": "Sökträff.", "status": "VERIFIERAT", "sources": [src("https://a.se/sok", "ett citat som inte finns")]},
            {"claim": "Påhittad.", "status": "INDIKATION", "sources": [src("https://d.se/aldrig")]},
            {"claim": "PDF.", "status": "VERIFIERAT", "sources": [src("https://c.se/arsredovisning.pdf", "omsättningen ökade")]},
        ]}
        notes = api.ground(data, self.ev)
        f = data["findings"]
        self.assertEqual((f[0]["status"], f[0]["sources"][0]["read"]), ("VERIFIERAT", True))
        self.assertEqual((f[1]["status"], f[1]["sources"][0]["read"]), ("INDIKATION", False))
        self.assertEqual((f[2]["status"], f[2]["sources"]), ("HYPOTES", []))
        self.assertEqual((f[3]["status"], f[3]["sources"][0]["read"]), ("VERIFIERAT", True))
        self.assertEqual(notes["osedda_källor"], 1)
        self.assertEqual(notes["citat_ej_bekräftade"], 1)
        self.assertEqual(notes["citat_i_pdf_ej_kontrollerade"], 1)
        self.assertEqual(data["fetched"], ["https://www.b.se/rapport/", "https://c.se/arsredovisning.pdf"])
        self.assertEqual(data["searches"], ["marknad tillväxt 2025"])

    def test_entities_field_without_seen_evidence_is_cleared(self):
        data = {"unit_id": "n", "entities": [{"name": "Bolag AB", "url": "https://b.se", "employees": 120, "country": "SE",
                                              "evidence": [{"field": "employees", "claim": "120.", "url": "https://d.se/x", "quote": "120"},
                                                           {"field": "country", "claim": "SE.", "url": "https://b.se/rapport", "quote": "marknaden"}]}]}
        notes = api.ground(data, self.ev, ["employees", "country"])
        e = data["entities"][0]
        self.assertIsNone(e["employees"])
        self.assertEqual(e["country"], "SE")
        self.assertIn("employees", e["unknowns"])
        self.assertEqual(notes["nollade_fält"], 1)

    def test_verdict_without_confirmed_quote_becomes_okant(self):
        data = {"unit_id": "chunk_1", "verdicts": [
            {"id": "F001", "verdict": "HÅLLER", "criterion": "HÅLLER", "sources": [src("https://a.se/sok", "inte på sidan")], "finding": "Ja."},
            {"id": "F002", "verdict": "DELVIS", "criterion": "DELVIS", "sources": [src("https://b.se/rapport", "42 procent")], "finding": "Delvis.", "correction": "41."}]}
        api.ground(data, self.ev)
        self.assertEqual(data["verdicts"][0]["verdict"], "OKÄNT")
        self.assertIn("kunde inte bekräftas", data["verdicts"][0]["finding"])
        self.assertEqual(data["verdicts"][1]["verdict"], "DELVIS")

    def test_extract_json(self):
        text = 'Här är svaret:\n```json\n{"unit_id": "T1-01", "findings": []}\n```\nKlart.'
        self.assertEqual(api.extract_json(text, "findings"), {"unit_id": "T1-01", "findings": []})
        self.assertIsNone(api.extract_json("inget json", "findings"))


# ---------------------------------------------------------------- a fake client for the call loop

def usage():
    return types.SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=5000,
                                 cache_creation_input_tokens=0,
                                 server_tool_use=types.SimpleNamespace(web_search_requests=1, web_fetch_requests=1))


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, messages):
        self.queue, self.calls = list(messages), []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(stream=self.stream))

    def stream(self, **params):
        self.calls.append(params)
        return FakeStream(self.queue.pop(0))


def message(content, stop, container=None):
    return types.SimpleNamespace(content=content, stop_reason=stop, usage=usage(), model="claude-sonnet-5-5",
                                 container=types.SimpleNamespace(id=container) if container else None, _request_id="req")


def run_job(client, cfg, job, versions):
    async def go():  # the semaphore must be made inside the loop on Python 3.9
        return await api.run_job(client, cfg, asyncio.Semaphore(1), job, versions)
    return asyncio.run(go())


class TestRunJob(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        with contextlib.redirect_stdout(io.StringIO()):
            subprocess.run([sys.executable, str(SCRIPTS / "swarm.py"), "init", str(self.tmp / "p"),
                            "--kind", "findings", "--name", "t"], check=True, capture_output=True)
        self.root = self.tmp / "p"
        swarm.ROOT = self.root
        self.cfg = swarm.load_cfg()
        self.cfg["hypotheses"] = ["H1"]

    def test_pause_turn_with_container_then_valid_file_and_log(self):
        doc = {"unit_id": "T1-01", "summary": "Kort.", "findings": [
            {"claim": "Marknaden växer.", "detail": "42 procent 2025.", "status": "VERIFIERAT",
             "sources": [src("https://b.se/rapport", "marknaden växte med 42 procent")],
             "hypotheses": [{"id": "H1", "effect": "stödjer"}], "implication": "Bra."}],
            "counter_evidence": [], "premise_breaks": [], "questions": [], "not_found": [], "searches": [], "fetched": []}
        first = message(blocks()[:3], "pause_turn", container="cont_1")
        final = message(blocks()[3:] + [Block(type="text", text=json.dumps(doc, ensure_ascii=False))], "end_turn")
        client = FakeClient([first, final])
        out = swarm.raw_path("T1-01", 1)
        job = {"label": "T1-01", "want": "findings", "out": out, "stage": "research", "model": "claude-sonnet-5-5",
               "system": "sys", "user": "u", "effort": "high"}
        versions = {"search": "web_search_20260318", "fetch": "web_fetch_20260318"}
        with contextlib.redirect_stdout(io.StringIO()):
            label, status, note = run_job(client, self.cfg, job, versions)
        self.assertEqual(status, "OK", note)
        self.assertEqual(client.calls[1]["container"], "cont_1")
        self.assertEqual(client.calls[1]["messages"][-1]["role"], "assistant")
        self.assertEqual(client.calls[0]["fallbacks"], "default")
        self.assertEqual(client.calls[0]["tools"][0]["max_uses"], swarm.budget(self.cfg, "searches_per_unit"))
        saved = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(saved["fetched"], ["https://www.b.se/rapport/", "https://c.se/arsredovisning.pdf"])
        rows = swarm.read_jsonl(self.root / "out" / "run_log.jsonl")
        self.assertEqual([r["continuation"] for r in rows], [0, 1])

    def test_cut_answer_is_a_failure_not_a_file(self):
        client = FakeClient([message([Block(type="text", text='{"unit_id": "T1-01", "findings": [')], "max_tokens")])
        out = swarm.raw_path("T1-01", 1)
        job = {"label": "T1-01", "want": "findings", "out": out, "stage": "research", "model": "claude-haiku-5-5",
               "system": "sys", "user": "u", "effort": "high"}
        with contextlib.redirect_stdout(io.StringIO()):
            _, status, note = run_job(client, self.cfg, job, {"search": "s", "fetch": "f"})
        self.assertEqual(status, "FEL")
        self.assertIn("max_tokens", note)
        self.assertFalse(out.exists())
        self.assertNotIn("fallbacks", client.calls[0])  # no server-side fallback for Haiku


class TestCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def project(self, kind):
        subprocess.run([sys.executable, str(SCRIPTS / "swarm.py"), "init", str(self.tmp / kind), "--kind", kind,
                        "--name", "t"], check=True, capture_output=True)
        return self.tmp / kind

    def run_api(self, root, *args):
        p = subprocess.run([sys.executable, str(root / "scripts" / "swarm_api.py"), *args],
                           capture_output=True, text=True, cwd=root)
        return p.returncode, p.stdout + p.stderr

    def test_init_copies_runner_and_dry_run_needs_no_network(self):
        root = self.project("findings")
        self.assertTrue((root / "scripts" / "swarm_api.py").exists())
        code, out = self.run_api(root, "run", "--dry")
        self.assertEqual(code, 0, out)
        self.assertIn("JOBB: 2", out)
        self.assertIn("Enhet T1-01", out)

    def test_corpus_is_light_only(self):
        root = self.project("corpus")
        code, out = self.run_api(root, "run", "--dry")
        self.assertEqual(code, 1)
        self.assertIn("Lätt-varianten", out)

    def test_cost(self):
        root = self.project("findings")
        row = {"stage": "research", "label": "T1-01", "model": "claude-opus-5-5", "input_tokens": 1_000_000,
               "output_tokens": 100_000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
               "web_search_requests": 10, "web_fetch_requests": 2}
        (root / "out" / "run_log.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        code, out = self.run_api(root, "cost")
        self.assertEqual(code, 0, out)
        self.assertIn("SUMMERING: 6.10 USD", out)


if __name__ == "__main__":
    unittest.main()
