"""Append-only job history in an owner-only SQLite file, never in the project."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import errno
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from analysis_rules import KINDS, STAGES, evaluate, fingerprint
from portfolio import ROOT, catalogue


class Invalid(ValueError):
    def __init__(self, message, duplicate=None):
        super().__init__(message)
        self.duplicate = duplicate


def field(obj, key, limit=240):
    value = obj.get(key, "")
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise Invalid(f"請確認文字格式，每欄最多 {limit} 字。")
    try:
        value.encode()
    except UnicodeError:
        raise Invalid("文字編碼無法辨識，請重新貼上。") from None
    return value.strip()


def check_date(value, clock=False):
    if value:
        try:
            parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M" if clock else "%Y-%m-%d")
            if parsed.isoformat(timespec="minutes")[:len(value)] != value:
                raise ValueError
        except ValueError:
            raise Invalid("請檢查日期和時間。") from None
    return value


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def canonical(url):
    """Ignore attribution parameters, retain job identifiers and SPA routes."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname or
                parts.username is not None or parts.password is not None or
                re.search(r"[\s\\]", url)):
            raise ValueError
        port = parts.port
        host = parts.hostname.lower()
        if port and (parts.scheme, port) not in [("http", 80), ("https", 443)]:
            host += f":{port}"
        pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                 if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "referrer"}]
        return urlunsplit(("", host, parts.path.rstrip("/"), urlencode(sorted(pairs)),
                           parts.fragment if parts.fragment.startswith(("/", "!")) else ""))
    except ValueError:
        raise Invalid("請填完整的 http 或 https 網址，不含登入資訊。") from None


def read_jd(form):
    jd = {k: field(form, k, n) for k, n in dict(
        company=160, title=180, source=160, url=2048, text=40000, checked=16, deadline=10, track=12
    ).items()}
    if not jd["title"] and not jd["url"] and not jd["text"]:
        raise Invalid("請至少填寫職稱、網址或職缺全文。")
    if jd["track"] not in ("engineering", "product"):
        raise Invalid("請選擇履歷方向。")
    canonical(jd["url"])
    check_date(jd["checked"], True)
    check_date(jd["deadline"])
    return jd


def same_job(jd, other):
    if jd["url"] and other["url"]:
        if canonical(jd["url"]) == canonical(other["url"]):
            return True
    same_org = normalize(jd["company"]) == normalize(other["company"])
    if jd["text"] and same_org and normalize(jd["text"]) == normalize(other["text"]):
        return True
    return (not (jd["url"] and other["url"]) and jd["company"] and jd["title"] and
            same_org and normalize(jd["title"]) == normalize(other["title"]))


def private_dir(path):
    path = Path(path).expanduser().absolute()
    if path.resolve() != path or path.is_relative_to(ROOT) or path == Path.home():
        raise Invalid("資料目錄須為專案外的獨立實體目錄。")
    if any((p / ".git").is_file() or (p / ".git" / "HEAD").exists() for p in [path, *path.parents]):
        raise Invalid("不能把私人資料放在 Git 工作目錄。")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    meta = path.stat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
        raise Invalid("請使用本人專用且權限為 700 的資料目錄。")
    return path


def require_fields(value, allowed):
    if not isinstance(value, dict) or not value.keys() <= set(allowed):
        raise Invalid("資料格式不符，請重新開啟職缺。")


def now():
    return datetime.now().isoformat(timespec="seconds")


def clear_assessment(job):
    job.update(edits={}, practice=["", "", ""], pick=None, draft=None)
    job.pop("practice_questions", None)


def preview_id(job, diff):
    return fingerprint(json.dumps([job["id"], job["version"], job["jd"]["track"], diff]))


def priority(row):
    # Nearer deadlines sort first within each actionable group.
    phase = row["stage"]
    order = {"優先投": 1, "先核對": 2, "先略過": 4}[row["rank"]]
    group = {"面試": 0, "已投": 3, "結案": 5}.get(phase, order)
    return group, row["deadline"] or "9999-12-31", row["title"].lower()


class Workspace:
    def __init__(self, folder, cards=None, templates=None):
        self.folder = private_dir(folder)
        self.path = self.folder / "workspace.sqlite3"
        self.templates = templates
        self._cards = cards
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise Invalid("不可使用連結作為私人資料檔。") from None
            raise
        try:
            mode = os.fstat(fd)
            if (mode.st_uid != os.getuid() or mode.st_mode & 0o077 or not stat.S_ISREG(mode.st_mode)
                    or mode.st_nlink != 1):
                raise Invalid("無法使用此資料檔，請檢查權限。")
        finally:
            os.close(fd)
        with self.conn() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS saves(
                id TEXT, rev INTEGER, version INTEGER, saved TEXT, event TEXT, payload TEXT,
                PRIMARY KEY(id,rev))""")

    @property
    def cards(self):
        return catalogue() if self._cards is None else self._cards

    @contextmanager
    def conn(self, write=False):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()

    @staticmethod
    def current(db):
        sql = """SELECT payload FROM saves JOIN
                 (SELECT id, MAX(rev) AS rev FROM saves GROUP BY id) USING(id, rev)
                 ORDER BY saved DESC"""
        return [json.loads(payload) for payload, in db.execute(sql)]

    @staticmethod
    def get(db, key, rev=None):
        clause = " AND rev=?" if rev is not None else ""
        row = db.execute("SELECT payload FROM saves WHERE id=?" + clause + " ORDER BY rev DESC LIMIT 1",
                         (key, rev) if rev is not None else (key,)).fetchone()
        if not row:
            raise Invalid("找不到這筆職缺或快照。")
        return json.loads(row[0])

    def summary(self):
        with self.conn() as db:
            jobs = self.current(db)
        result = []
        cards = self.cards
        for j in jobs:
            a = evaluate(j, cards)
            result.append({k: j[k] for k in ("id", "rev", "version", "stage")} |
                          {"applied_version": j["application"]["version"] if j["application"] else None} |
                          {k: j["jd"][k] for k in ("company", "title", "deadline", "track")} |
                          {k: a[k] for k in ("rank", "reason", "task", "tab")})
        return sorted(result, key=priority)

    def view(self, key):
        with self.conn() as db:
            job = self.get(db, key)
            history = [dict(rev=r, version=v, saved=t, event=e) for r, v, t, e in db.execute(
                "SELECT rev,version,saved,event FROM saves WHERE id=? ORDER BY rev DESC", (key,))]
        cards = self.cards
        a = evaluate(job, cards)
        a["preview"] = preview_id(job, a["diff"])
        a["current"] = bool(job["draft"] and job["draft"]["id"] == a["preview"] and a["diff"])
        return {"job": job, "history": history, "analysis": a, "cards": cards}

    def export(self, data):
        from latex_export import TEMPLATES, selection, bundle
        require_fields(data, ["id", "rev", "template"])
        with self.conn(True) as db:
            job = self.get(db, field(data, "id"))
            name, draft = field(data, "template"), job["draft"]
            track = job["jd"]["track"]
            diff = evaluate(job, self.cards)["diff"]
            if (type(data.get("rev")) is not int or data["rev"] != job["rev"] or
                    not draft or not draft.get("confirmed") or not diff or draft["diff"] != diff or
                    draft["id"] != preview_id(job, diff) or TEMPLATES.get(name) != track):
                raise Invalid("請核對作品、職缺版本與模板方向，重新預覽並確認改稿。")
            try:
                content = selection(diff)
                package = bundle(self.templates, name, track, content) if self.templates else None
            except (ValueError, OSError):
                raise Invalid("無法核對模板或摘錄。請檢查指定的模板資料夾與主檔。") from None
            base = self.folder / "exports" / job["id"] / f'v{job["version"]}' / draft["id"] / name
            dest = private_dir(base / uuid4().hex[:10])
            files = {"selection.tex": content}
            if package:
                files[name + ".zip"] = package
            for filename, payload in files.items():
                fd = os.open(dest / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload)
            return {"directory": str(dest), "files": list(files)}

    def save(self, data):
        """One transaction for conflict detection, stage guard and immutable snapshot."""
        require_fields(data, ["id", "rev", "action", "form"])
        action, key, form = field(data, "action"), field(data, "id"), data.get("form")
        if not isinstance(form, dict):
            raise Invalid("缺少表單。")
        with self.conn(True) as db:
            if key:
                job = self.get(db, key)
                if type(data.get("rev")) is not int or job["rev"] != data["rev"]:
                    raise Invalid("這筆職缺已有更新。請重新開啟，確認後再儲存。")
            elif action == "jd":
                key = uuid4().hex
                job = dict(id=key, rev=0, version=0, jd={}, stage="收藏", note="", next="",
                           date=date.today().isoformat(), resume="", application=None)
                clear_assessment(job)
            else:
                raise Invalid("請先儲存職缺。")
            before = json.dumps(job, sort_keys=True)
            if action == "jd":
                require_fields(form, ["title", "company", "source", "url", "text", "checked", "deadline", "track"])
                jd = read_jd(form)
                for other in self.current(db):
                    if other["id"] != key and same_job(jd, other["jd"]):
                        raise Invalid("已收藏相同職缺。請開啟既有紀錄更新。", other["id"])
                old = job["jd"]
                if job["rev"] == 0:
                    event = "收藏職缺"
                elif any(jd[k] != old[k] for k in ("title", "company", "url", "text", "deadline")):
                    event = "職缺改版"
                else:
                    event = "更新來源或方向"
                if event != "更新來源或方向":
                    job["version"] += 1
                if not old or any(jd[k] != old[k] for k in ("title", "company", "text")):
                    clear_assessment(job)
                elif jd["track"] != old["track"] or event == "職缺改版":
                    job["draft"] = None
                job["jd"] = jd
            else:
                event = self.update(job, action, form)
            if before != json.dumps(job, sort_keys=True):
                job["rev"] += 1
                db.execute("INSERT INTO saves VALUES(?,?,?,?,?,?)",
                           (key, job["rev"], job["version"], now(), event,
                            json.dumps(job, ensure_ascii=False)))
        return key

    def update(self, job, action, form):
        a = evaluate(job, self.cards)
        if action == "review":
            require_fields(form, ["key", "kind", "answer", "memo"])
            key, kind, answer = (field(form, k) for k in ("key", "kind", "answer"))
            if (key not in {r["key"] for r in a["rows"]} or kind not in KINDS
                    or answer not in ("", "yes", "no", "check")):
                raise Invalid("需求已改變，請重新核對。")
            text = next(r["text"] for r in a["rows"] if r["key"] == key)
            job["edits"][key] = dict(text=text, kind=kind, answer=answer if kind == "must" else "",
                                     memo=field(form, "memo", 1000))
            job["draft"] = None
            return "核對職缺條件"
        if action == "pick":
            require_fields(form, ["projects"])
            keys = form.get("projects")
            if (not isinstance(keys, list) or
                    any(type(k) is not str or k not in a["available"] for k in keys)
                    or len(set(keys)) != len(keys)):
                raise Invalid("只能選擇有本人佐證的相關作品。")
            job.update(pick=keys, draft=None)
            return "選擇作品"
        if action in ("draft", "confirm"):
            require_fields(form, ["preview", "confirmed"])
            revision = preview_id(job, a["diff"])
            if not a["diff"] or field(form, "preview") != revision:
                raise Invalid("改稿或證據已變更，請重新核對。")
            if action == "confirm":
                if (not job["draft"] or job["draft"]["id"] != revision or
                        form.get("confirmed") is not True or job["draft"]["diff"] != a["diff"]):
                    raise Invalid("須先保存改稿，再由本人確認。")
                job["draft"]["confirmed"] = True
                return "確認履歷改稿"
            job["draft"] = dict(version=job["version"], id=revision, diff=a["diff"],
                                track=job["jd"]["track"], confirmed=False)
            return "保存履歷改稿"
        if action == "practice":
            require_fields(form, ["answers"])
            if not isinstance(form.get("answers"), list) or len(form["answers"]) != 3:
                raise Invalid("練習格式有誤。")
            job["practice"] = [field({"x": s}, "x", 6000) for s in form["answers"]]
            if any(job["practice"]):
                job.setdefault("practice_questions", a["prompts"])
            else:
                job.pop("practice_questions", None)
            return "保存面試練習"
        if action == "log":
            require_fields(form, ["stage", "note", "date", "next", "resume", "confirmed"])
            stage, resume = field(form, "stage"), field(form, "resume")
            day = check_date(field(form, "date"))
            if stage not in STAGES or not day:
                raise Invalid("請選擇有效進度與紀錄日期。")
            if stage == "已投" and (job["stage"] != "已投" or
                                   (job.get("application") or {}).get("version") != job["version"]):
                if form.get("confirmed") is not True or not resume or day > date.today().isoformat():
                    raise Invalid("標記已投須本人確認，並填實際投遞日期與履歷版本。")
                draft = job["draft"]
                if draft and (draft["id"] != resume or draft["id"] != preview_id(job, a["diff"])):
                    draft = None
                job["application"] = dict(version=job["version"], date=day, resume=resume,
                                           jd=job["jd"], draft=draft, confirmed=True)
            job.update(stage=stage, resume=resume, date=day, note=field(form, "note", 6000),
                       next=field(form, "next", 300))
            return "進度 · " + stage
        raise Invalid("不支援此操作。")


def seed_demo(store):
    """Only for a fresh, disposable demo directory."""
    examples = [
        ("岸光資料社", "AI 應用工程師", "engineering", 4,
         "工作內容\n- 針對檢索失敗案例進行評估\n必備條件\n- GraphRAG\n- Neo4j\n加分條件\n- Docker"),
        ("林徑工作室", "技術產品專員", "product", 9,
         "工作內容\n- 規劃聊天機器人的系統設計\n必備條件\n- 需求釐清\n- 團隊協調\n加分條件\n- API 整合"),
        ("霧海研究社", "搜尋服務工程師", "engineering", 6,
         "工作內容\n- 改善跨文件檢索\n必備條件\n- 須於四週內到職\n- 具備當地工作許可\n加分條件\n- Rust"),
        ("石庭開發室", "資深平台工程師", "engineering", 13,
         "工作內容\n- 改善部署流程\n必備條件\n- 至少五年全職工程經驗"),
    ]
    for index, (company, title, track, days, text) in enumerate(examples):
        jd = dict(company=company, title=title, text=text, track=track, source="虛構職缺",
                  url=f"https://example.invalid/roles/{index+1}", checked=now()[:16],
                  deadline=(date.today() + timedelta(days=days)).isoformat())
        key = store.save(dict(action="jd", form=jd))
        if index == 3:
            row = store.view(key)["analysis"]["rows"][-1]
            store.save(dict(action="review", id=key, rev=1, form=dict(
                key=row["key"], kind="must", answer="no", memo="虛構示範，假設不符合年資門檻。")))
