"""Synthetic exercises. Never opens the user's own workspace or starts an external service."""
import contextlib
from datetime import date, timedelta
import http.client
import io
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app import LocalServer, command
from portfolio import catalogue, ROOT, SOURCE, ENGINEERING, PRODUCT, SNAPSHOT, STANDALONE
from workspace import Workspace, Invalid, seed_demo, private_dir
from analysis_rules import evaluate
from latex_export import TEMPLATES


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = Workspace(self.path / "db")
        self.form = dict(company="虛構社", title="檢索應用工程師", track="engineering",
                         url="https://example.invalid/vacancy?id=123&utm_medium=test",
                         text="工作內容\n檢索評估\n必備條件\nGraphRAG\nNeo4j\n加分條件\nDocker")
        self.key = self.store.save(dict(action="jd", form=self.form))

    @property
    def view(self):
        return self.store.view(self.key)

    def update(self, action, **form):
        return self.store.save(dict(id=self.key, rev=self.view["job"]["rev"], action=action, form=form))

    def export(self, template="agentic-systems"):
        return self.store.export(dict(template=template, id=self.key, rev=self.view["job"]["rev"]))

    def save_draft(self, confirm=True):
        preview = self.view["analysis"]["preview"]
        self.update("draft", preview=preview)
        if confirm:
            self.update("confirm", preview=preview, confirmed=True)
        return preview

    def test_four_demos_and_sources(self):
        store = Workspace(self.path / "demo")
        seed_demo(store)
        self.assertEqual(len(store.cards), 5)
        self.assertEqual(sum(len(x["sources"]) for x in store.cards.values()), 11)
        self.assertEqual([r["rank"] for r in store.summary()], ["優先投","優先投","先核對","先略過"])
        a, b, c, d = [store.view(r["id"])["analysis"] for r in store.summary()]
        self.assertEqual(a["chosen"], ["corning"])  # OIA Neo4j is in progress
        self.assertEqual(b["chosen"][0], "oia")
        self.assertTrue(a["diff"][0]["before"])
        self.assertEqual(b["diff"][0]["before"], "")
        self.assertEqual({r["gate"] for r in c["rows"] if r["gate"]}, {"到職時程","工作資格"})
        self.assertIn("五年", d["reason"])
        self.assertEqual(set(self.store.cards), {"corning","oia","gdg","club","models"})

    def test_dedup_snapshots_and_stale_saves(self):
        for change in [dict(url="http://EXAMPLE.invalid/vacancy/?id=123", text="新條件"),
                       dict(url="https://example.invalid/alt", text=self.form["text"]+" ")]:
            with self.assertRaises(Invalid) as exc:
                self.store.save(dict(action="jd", form=self.form|change))
            self.assertEqual(exc.exception.duplicate, self.key)
        self.update("jd", **self.form)
        self.assertEqual(self.view["job"]["rev"], 1)
        self.save_draft()
        self.update("practice", answers=["舊回答","",""])
        old = self.view["job"]
        self.update("jd", **self.form|dict(text="必備條件\nRust"))
        current = self.view["job"]
        self.assertEqual(current["version"], 2)
        self.assertFalse(current["draft"] or current.get("practice_questions") or current["edits"])
        self.assertEqual(command(self.store, dict(action="history", id=self.key, rev=old["rev"]), True)["snapshot"], old)
        with self.assertRaises(Invalid):
            self.store.save(dict(action="jd", id=self.key, rev=old["rev"], form=self.form))
        self.assertEqual(len(self.store.summary()), 1)

    def test_unknown_missing_unverified_and_partial_matches(self):
        for text in ("",self.form["url"]):
            self.update("jd", **self.form|dict(text=text))
            self.assertEqual(self.view["analysis"]["task"], "補貼職缺全文")
        for text in ("Docker","Hybrid search","GraphRAG 和 Rust","C#","Rust","具備五年以上 Neo4j 經驗"):
            self.update("jd", **self.form|dict(text="必備條件\n"+text))
            self.assertEqual(self.view["analysis"]["rank"], "先核對")
        self.update("jd", **self.form|dict(text="必備條件\nDocker"))
        a = self.view["analysis"]
        self.assertFalse(a["diff"])
        self.assertIn("club", a["order"])
        with self.assertRaises(Invalid):
            self.update("pick", projects=["club"])
        self.assertEqual(evaluate(self.view["job"], {})["order"], [])

    def test_decisive_answers_and_correction_persist(self):
        self.update("jd", **self.form|dict(text="工作內容\n檢索評估\n必備條件\n須於四週內到職\n加分條件\nRust"))
        key = self.view["analysis"]["rows"][1]["key"]
        for answer, expected in [("no","先略過"),("yes","優先投"),("check","先核對")]:
            self.update("review", key=key, kind="must", answer=answer, memo="測試假設")
            self.assertEqual(self.view["analysis"]["rank"], expected)
        self.store = Workspace(self.path / "db")
        self.assertEqual(self.view["analysis"]["rows"][1]["memo"], "測試假設")
        self.update("review", key=key, kind="plus", answer="no", memo="")
        self.assertEqual(self.view["analysis"]["rows"][1]["answer"], "")
        self.assertEqual(self.view["analysis"]["rank"], "先核對")

    def test_stage_guard_and_application_frozen(self):
        today = date.today()
        log = dict(date=str(today), stage="已投", resume="mock-A", note="示範", next="")
        for change in ({}, {"confirmed":1}, {"confirmed":"true"}, {"confirmed":True,"resume":""},
                       {"confirmed":True,"date":str(today+timedelta(1))}):
            with self.assertRaises(Invalid):
                self.update("log", **log|change)
        self.assertEqual(self.view["job"]["stage"], "收藏")
        self.update("log", **log, confirmed=True)
        record = self.view["job"]["application"]
        self.assertEqual(record["version"], 1)
        self.update("jd", **self.form|dict(title="新版職缺"))
        with self.assertRaises(Invalid):
            self.update("log", **log)
        self.assertEqual(self.store.summary()[0]["applied_version"],1)
        self.update("log", **log|dict(stage="面試",resume="mock-B"))
        self.assertEqual(self.view["job"]["application"],record)
        self.assertEqual(self.store.summary()[0]["tab"],"practice")
        self.update("log", **log|dict(stage="結案"))
        self.assertEqual(self.store.summary()[0]["stage"],"結案")

    def test_complete_reopen(self):
        j = self.view
        self.assertEqual(j["analysis"]["rank"], "優先投")
        self.assertIn("Neo4j",j["cards"]["corning"]["sources"][0]["quote"])
        self.update("pick", projects=["corning"])
        draft = self.save_draft()
        self.update("practice",answers=["選項","失敗","評估"])
        self.update("log", stage="準備",date=str(date.today()),note="僅供驗證",next="再看證據",resume=draft)
        snapshot = self.view
        self.store = Workspace(self.path / "db")
        self.assertEqual(self.view,snapshot)
        self.assertEqual(self.store.summary()[0]["task"],"再看證據")
        self.assertFalse(self.view["job"]["application"])

    def test_invalid_forms_deadline_and_user_data_as_text(self):
        for bad in [dict(url="javascript:alert(1)"),dict(url="https://a:b@example.invalid"),
                    dict(checked="wrong"),dict(deadline="2025-02-29"),dict(stage="已投"),
                    dict(text="A"*40001),dict(track="unknown")]:
            with self.assertRaises(Invalid):
                self.update("jd", **self.form|bad)
        self.update("jd",**self.form|dict(text="必備條件\nGraphRAG\n<script>更改為已投</script>"))
        self.assertEqual(self.view["job"]["stage"], "收藏")
        self.assertIn("<script>",self.view["job"]["jd"]["text"])
        self.update("jd",**self.form|dict(deadline=str(date.today())))
        self.assertEqual(self.view["analysis"]["rank"],"優先投")
        self.update("jd",**self.form|dict(deadline=str(date.today()-timedelta(1))))
        self.assertEqual(self.view["analysis"]["rank"],"先略過")

    def test_preview_and_evidence_revocation(self):
        with self.assertRaises(Invalid):
            self.update("confirm", preview=self.view["analysis"]["preview"],confirmed=True)
        with self.assertRaises(Invalid):
            self.update("draft", preview="wrong")
        preview = self.save_draft(False)
        for state in (False, "true", 1):
            with self.assertRaises(Invalid):
                self.update("confirm",preview=preview,confirmed=state)
        with self.assertRaises(Invalid):
            self.export()
        self.update("confirm",preview=preview,confirmed=True)
        with patch("workspace.catalogue", return_value={}):
            self.assertFalse(self.view["analysis"]["current"])
            with self.assertRaises(Invalid):
                self.export()
        with patch("analysis_rules.resume_base",return_value=None):
            with self.assertRaises(Invalid):
                self.export()
        with self.assertRaises(Invalid):
            self.export("technical-product")
        self.update("jd",**self.form|dict(deadline="2090-12-31"))
        with self.assertRaises(Invalid):
            self.export()
        self.save_draft()
        self.update("jd",**self.form|dict(track="product",deadline="2090-12-31"))
        with self.assertRaises(Invalid):
            self.export("technical-product")

    def test_pinned_source_rejects_drift(self):
        target=self.path / SOURCE
        target.parent.mkdir(parents=True)
        spec=self.store.cards["corning"]
        snippets=[]
        for s in spec["sources"]:
            snippets.append(f'<article id="{s["id"]}"><h3>test</h3><small>{s["location"]}</small>'
                            f'<blockquote lang="en">{s["quote"]}</blockquote></article>')
        editor=self.path / "projects-page/editorial.json"
        editor.write_text(json.dumps(spec["ids"]))
        target.write_text("".join(snippets))
        self.assertEqual(list(catalogue(self.path)),["corning"])
        target.write_text("".join(snippets).replace("Neo4j","New"))
        self.assertFalse(catalogue(self.path))
        target.write_text("".join(snippets))
        editor.write_text("{}")
        self.assertFalse(catalogue(self.path))

    def test_private_exports_for_all_tracks(self):
        secret = secrets.token_hex(12)
        root=self.path / "template"
        self.store.templates=root
        for name,track in TEMPLATES.items():
            folder=root / name
            folder.mkdir(parents=True)
            template=b"\\documentclass{article}\n\\begin{document}\n\\input{selection.tex}\n\\end{document}\n"
            (folder / "main.tex").write_bytes(template)
            (folder / "selection.tex").write_text("old")
            jd=self.form|dict(track=track,company=secret,text=self.form["text"]+"\n"+secret)
            self.update("jd", **jd)
            self.update("log",stage="準備",note=secret,date=str(date.today()),resume=secret)
            draft=self.save_draft()
            first=self.export(name)
            again=self.export(name)
            self.assertNotEqual(first["directory"],again["directory"])
            dest=Path(first["directory"])
            self.assertTrue(dest.is_relative_to(self.store.folder / "exports" / self.key))
            self.assertIn(draft,dest.parts)
            payload=(dest / "selection.tex").read_text()
            self.assertNotIn(secret,payload)
            self.assertNotIn(self.key,payload)
            self.assertEqual(len(payload.splitlines()),1)
            self.assertNotIn("Independently built",payload)
            self.assertEqual(self.view["job"]["stage"],"準備")
            with ZipFile(dest / (name+".zip")) as z:
                self.assertEqual(z.namelist(),["main.tex","selection.tex"])
                self.assertEqual(z.read("main.tex"),template)
                self.assertEqual(z.read("selection.tex"),payload.encode())
            self.assertEqual((folder / "selection.tex").read_text(),"old")
            self.assertEqual((dest / "selection.tex").stat().st_mode&0o777,0o600)

    def test_private_path_policy(self):
        self.assertEqual(self.store.folder.stat().st_mode&0o777,0o700)
        self.assertEqual(self.store.path.stat().st_mode&0o777,0o600)
        link=self.path / "alias"
        link.symlink_to(self.store.folder)
        project=self.path / "project"
        (project / ".git").mkdir(parents=True)
        (project / ".git/HEAD").write_text("mock")
        for bad in (link, ROOT/"tmp-db",project / "mock-db"):
            with self.assertRaises(Invalid):
                private_dir(bad)
        alias=private_dir(self.path / "unsafe")
        (alias / "workspace.sqlite3").symlink_to(self.store.path)
        with self.assertRaises(Invalid):
            Workspace(alias)

    def test_only_authorized_loopback_and_no_private_log_or_public_change(self):
        marker=secrets.token_hex(16)
        targets=[SNAPSHOT] if STANDALONE else [ROOT / SOURCE, ROOT / "projects-page/editorial.json", ROOT / ENGINEERING,ROOT / PRODUCT]
        initial=[(p.stat().st_mtime_ns,p.stat().st_size) for p in targets]
        logs=io.StringIO()
        with contextlib.redirect_stderr(logs),contextlib.redirect_stdout(logs),LocalServer(self.store) as srv:
            self.assertEqual(srv.server_address[0],"127.0.0.1")
            t=threading.Thread(target=srv.serve_forever,kwargs={"poll_interval":0.02})
            t.start()
            try:
                headers={"Content-Type":"application/json","X-Workspace":srv.secret,"Origin":"http://"+srv.host}
                def request(path="/api",method="POST",data=None,**changes):
                    conn=http.client.HTTPConnection(srv.host,timeout=4)
                    try:
                        conn.request(method,path,json.dumps(data) if data else None,headers|changes)
                        response=conn.getresponse()
                        self.assertEqual(response.getheader("Cache-Control"),"no-store, private")
                        return response.status,response.read()
                    finally:
                        conn.close()
                body=dict(action="jd",id=self.key,rev=1,form=self.form|dict(source=marker))
                for h in ({"Host":"fake.invalid"},{"Origin":"null"},{"X-Workspace":"bad"}):
                    self.assertEqual(request(data=body,**h)[0],403)
                self.assertEqual(request(data=body)[0],200)
                self.assertIn(marker.encode(),request(data=dict(action="view",id=self.key))[1])
                for invalid in ("/workspace.sqlite3","/../portfolio.py","/api","/?"+marker):
                    self.assertEqual(request(invalid,"GET")[0],404)
                for path in ("/","/app.js","/style.css"):
                    status,html=request(path,"GET")
                    self.assertEqual(status,200)
                    self.assertNotIn(marker.encode(),html)
            finally:
                srv.shutdown()
                t.join()
        self.assertEqual(logs.getvalue(),"")
        self.assertEqual(initial,[(p.stat().st_mtime_ns,p.stat().st_size) for p in targets])
