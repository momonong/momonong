"""Deterministic local advice, deliberately independent of the public search service."""
import re
import unicodedata
from datetime import date
from hashlib import sha256

from portfolio import resume_base
from requirements_parser import parse_requirements

# As in Projects, a mention of Docker supports a container example, not vice versa.
TERMS = {
    "GraphRAG": r"graph[ -]?rag|圖譜檢索",
    "RAG": r"(?<![a-z])rag(?![a-z])|retrieval.augmented|檢索增強",
    "Neo4j": r"neo4j",
    "檢索評估": r"檢索.{0,8}(評估|驗證|測試)|檢索失敗|evaluat\w* .{0,12}retrieval|retrieval evaluation",
    "資料匯入": r"資料(匯入|導入|攝取)|data ingestion",
    "混合檢索": r"混合檢索|hybrid (search|retrieval)",
    "向量檢索": r"向量(檢索|搜尋)|vector (search|retrieval)",
    "檢索": r"檢索|跨文件搜尋|retrieval",
    "BM25": r"bm25",
    "聊天機器人": r"聊天機器人|chat[ -]?bots?|對話機器人",
    "LINE": r"\bline (bot|account|chat)|line\s*(聊天|機器人)",
    "NLP": r"自然語言處理|\bnlp\b|natural language processing",
    "教學": r"教學|課程設計|教案|teach(?:ing)?\b|curriculum",
    "需求釐清": r"需求(釐清|訪談|分析|管理|整理|確認|定義|蒐集|規劃)|(?:釐清|蒐集|定義|收集|整理|分析).{0,6}需求|requirements? (gathering|discovery|analysis)|(?:clarify|gather|define|translate).{0,28}requirements?",
    "系統設計": r"系統設計|system design",
    "團隊協調": r"團隊協調|協調.{0,6}團隊|專案協調|team coordination|coordinat\w*.{0,20}team",
    "跨部門合作": r"跨(單位|部門|團隊|職能)|stakeholder|cross.functional",
    "優先順序": r"優先(順序|級|排序)|prioriti[zs]|priorities",
    "API整合": r"api\s*(整合|串接)|(?:整合|串接)\s*api|api integration",
    "活動報名": r"活動報名|event registration",
    "資料匯出": r"資料匯出|data export",
    "部署": r"部署|正式上線|deploy\w*|production rollout",
    "故障恢復": r"故障(恢復|復原)|failure recovery",
    "容器": r"容器|container\w*",
    **{s: rf"(?<![a-z0-9_]){re.escape(s)}(?![a-z0-9_])" for s in (
        "Linux", "Docker", "FastAPI", "vLLM", "Transformers", "Python", "Go", "Kubernetes",
        "Rust", "Java", "JavaScript", "TypeScript", "C#", "SQL", "PostgreSQL", "AWS", "GCP",
        "Azure", "MySQL", "PyTorch", "React", "Kafka", "Terraform", "Spark", "Redis", "LLM",
    )},
}
PATTERNS = {tag: re.compile(expr, re.I) for tag, expr in TERMS.items()}
KINDS = {"must": "必備", "plus": "加分", "task": "工作內容", "unknown": "待分類", "ignore": "不列入"}
STAGES = ("收藏", "準備", "已投", "面試", "結案")


def fingerprint(s):
    return sha256(s.encode()).hexdigest()[:16]


def match(text, cards):
    folded = unicodedata.normalize("NFKC", text)
    terms = [k for k, pattern in PATTERNS.items() if pattern.search(folded)]
    if "檢索" in terms and set(terms) & {"檢索評估", "向量檢索", "混合檢索", "RAG", "GraphRAG"}:
        terms.remove("檢索")
    matches, direct = [], set()
    for key, card in cards.items():
        refs, tags = [], set()
        for s in card["sources"]:
            hits = set(terms).intersection(s["tags"])
            if not hits:
                continue
            tags.update(hits)
            refs.append(s["id"])
            if s["level"] == "本人陳述" and key != "gdg":
                direct.update(hits)
        if refs:
            personal = any(s["id"] in refs and s["level"] == "本人陳述" for s in card["sources"])
            matches.append({"project": key, "sourceIds": refs, "terms": sorted(tags), "personal": personal})
    matches.sort(key=lambda m: (not m["personal"], -len(m["terms"])))
    missing = [t for t in terms if t not in direct]
    return matches, missing


def breakdown(jd, cards, edits):
    rows = []
    for i, row in enumerate(parse_requirements(jd["text"])):
        key = fingerprint(str(i) + "|" + row["text"])
        edit = edits.get(key, {})
        kind = edit.get("kind", row["kind"])
        found, missing = match(row["text"], cards)
        gate = row["gate"]
        answer = edit.get("answer", "") if kind == "must" else ""
        # Keywords establish relevance only. A complete mandatory sentence can
        # contain unparsed constraints: only exact, simple terms can stand alone.
        standalone = re.sub(r"[\s.。]+$", "", row["text"]).strip().lower()
        exact = any(standalone == term.lower() for m in found for term in m["terms"])
        unsure = bool(gate or missing or not exact)
        auto = "check" if unsure else "evidence"
        verdict = (answer or auto) if kind == "must" else ""
        reason = gate or ("待補本人證據 · " + "、".join(missing) if missing else
                          ("僅有部分文字線索" if found else "未找到相符的公開段落"))
        rows.append({**row, "key": key, "kind": kind, "answer": answer,
                     "memo": edit.get("memo", ""), "matches": found, "reason": reason,
                     "verdict": verdict, "missing": missing})
    return rows


def advice(job, rows, today):
    jd = job["jd"]
    if jd["deadline"] and jd["deadline"] < today:
        return "先略過", "已過記錄的截止日。若已延長，請更新日期。", "查核截止日", "edit"
    if not jd["text"] or re.fullmatch(r"https?://\S+", jd["text"], re.I):
        return "先核對", "還沒有職缺全文。工作台不會開啟網址。", "補貼職缺全文", "edit"
    if not rows:
        return "先核對", "未辨認出職缺條件，請確認全文或分行列出工作與要求。", "檢查原文", "edit"
    must = [r for r in rows if r["kind"] == "must"]
    failed = [r for r in must if r["verdict"] == "no"]
    pending = [r for r in must if r["verdict"] == "check"]
    if failed:
        return "先略過", "已確認不符合必備條件「" + failed[0]["text"][:90] + "」。", "檢查必備條件", "fit"
    if pending:
        first = pending[0]
        return "先核對", f"尚有 {len(pending)} 項必備條件未確認。先看「{first['text'][:75]}」。", "核對必備條件", "fit"
    if not must or any(r["kind"] == "unknown" for r in rows):
        return "先核對", "還有未分類的句子或尚未列出必備條件，請依職缺原文核對。", "核對需求分類", "fit"
    if not any(m["personal"] for r in rows if r["kind"] in ("task", "must") for m in r["matches"]):
        return "先核對", "必備條件已核對，但工作內容或必備條件仍缺本人作品佐證。", "確認可用作品", "work"
    explicit = sum(r["answer"] == "yes" for r in must)
    coverage = []
    if explicit:
        coverage.append(f"{explicit} 項由你確認符合")
    if explicit < len(must):
        coverage.append(f"{len(must)-explicit} 項有本人作品佐證")
    return ("優先投", f"必備條件中，{'，'.join(coverage)}。加分項不影響判斷。",
            "檢視作品選材" if not job["draft"] else "核對投遞版本", "work" if not job["draft"] else "log")


def bullet(card, terms, track):
    if card["id"] == "corning":
        if track == "product" or "檢索評估" in terms:
            return ("Used previously reported retrieval failures to evaluate a GraphRAG workflow "
                    "I built with Neo4j for documents missed by semantic search.")
        if "資料匯入" in terms:
            return ("Designed a Neo4j graph structure and data ingestion pipeline for GraphRAG "
                    "to retrieve related documents missed by semantic search.")
    if card["id"] == "oia" and track == "engineering" and {"RAG", "LINE", "聊天機器人"} & set(terms):
        return ("Lead technical development of a RAG chatbot for international students on LINE, "
                "translating university staff requirements into system design and development priorities.")
    return card["bullet"]


def evaluate(job, cards, today=None):
    today = today or date.today().isoformat()
    rows = breakdown(job["jd"], cards, job["edits"])
    rank, reason, task, tab = advice(job, rows, today)
    scores, relevant = {}, {}
    for row in rows:
        weight = {"must": 4, "task": 3, "plus": 1}.get(row["kind"], 0)
        if weight:
            for hit in row["matches"]:
                key = hit["project"]
                scores[key] = scores.get(key, 0) + weight * len(hit["terms"])
                if hit["personal"]:
                    relevant.setdefault(key, set()).update(hit["terms"])
    order = sorted(scores, key=lambda k: (k not in relevant, -scores[k]))
    available = [k for k in order if k in relevant and cards[k].get("bullet")]
    chosen = job["pick"] if job["pick"] is not None else available[:2]
    chosen = [k for k in chosen if k in available]
    track = job["jd"]["track"]
    diff = []
    for key in chosen:
        card = cards[key]
        base = resume_base(card, track)
        if base:
            terms = sorted(relevant[key])
            diff.append({**base, "project": key, "after": bullet(card, terms, track), "terms": terms,
                         "refs": [s["version"] for s in card["sources"] if s["level"] == "本人陳述"]})
    focus = (chosen or order or [None])[0]
    topic = next((r["text"][:72] for k in ("task", "must") for r in rows
                  if r["kind"] == k and any(m["project"] == focus for m in r["matches"])), "")
    if not topic:
        topic = next((r["text"][:72] for r in rows if r["kind"] in ("task", "must")), "這份工作")
    story = cards[focus]["angle"] if focus else "一個你親自參與過的案例"
    prompts = [
        f"針對「{topic}」，你會如何用{story}說明取捨？當時還有哪些選擇，哪個限制左右了你的決定？",
        f"回想{story}，有沒有一次結果不如預期？你如何定位問題、調整做法，哪些工作由夥伴負責？",
        f"要證明你能處理「{topic}」，你會拿哪份紀錄？如何選基準、確認改善，又有哪些結論仍缺證據？",
    ]
    stage = job["stage"]
    if stage == "面試":
        task, tab = "練習面試回答", "practice"
    elif stage == "已投":
        task, tab = "確認後續進度", "log"
    elif stage == "結案":
        task, tab = "查看結案紀錄", "log"
    if job["next"] and stage != "結案":
        task, tab = job["next"], "log"
    return dict(rank=rank, reason=reason, task=task, tab=tab, rows=rows,
                chosen=chosen, available=available, order=order, diff=diff, prompts=prompts)
