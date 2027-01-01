"""Read-only projection. Nothing in the public site imports this module."""
from hashlib import sha256
from html import unescape
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "projects-page/public/sources/index.html"
ENGINEERING = "resumes/engineering/content.txt"
PRODUCT = "resumes/technical-product/main.tex"
SNAPSHOT = Path(__file__).resolve().with_name("excerpts.json")
# A stand-alone distribution contains only the reviewed excerpts. Never fall back
# when a source inside an existing editorial workspace has been removed.
STANDALONE = not any((ROOT / name).exists() for name in ("projects-page", "resumes"))

# Bind editorial judgements to reviewed passages, not merely to names of projects.
# Each tag is attached to the specific passage that supports it.
PASSAGES = {
    "r-corning-intro": ("7fcf39794105f82a65724528", "本人陳述", "GraphRAG 檢索 RAG"),
    "li-corning": ("c8989bf6ba031f05d1337982", "本人陳述", "GraphRAG 檢索 RAG Neo4j 資料匯入 檢索評估"),
    "r-oia-role": ("9530741db1ebea2406fcb851", "本人陳述", "RAG 聊天機器人 LINE"),
    "li-oia": ("a8d4fea80cf36505e11da15e", "本人陳述", "需求釐清 團隊協調 跨部門合作"),
    "r-oia-users": ("3d8d89662f148851a3c0bbf8", "本人陳述", "團隊協調 跨部門合作 需求釐清 系統設計 優先順序 聊天機器人"),
    "r-oia-future": ("a36c858afc166b3f0c04d2b6", "開發中", "混合檢索 BM25 Neo4j 向量檢索"),
    "r-gdg": ("2843b1e7ebf052161243ccee", "本人陳述", "NLP 教學 API整合 聊天機器人 團隊協調"),
}
# These are public editorial abstracts, not upstream source code or personal claims.
ABSTRACTS = {
    "f-engine": ("d5bf02797f79080c8c67c983", "歷史架構", "FastAPI Docker Linux 容器"),
    "f-registry": ("8d630d58b2f5582cb51cdf44", "部署摘要", "Docker 部署"),
    "f-features": ("01416b6c544567777d01d59d", "功能摘要", "活動報名 資料匯出"),
    "m-linux": ("ca65d7a976491b3c6b63270b", "本機實測", "Linux Docker vLLM Transformers 容器 故障恢復"),
}
PROJECTS = {
    "corning": {
        "name": "Corning · GraphRAG",
        "ids": ["li-corning", "r-corning-intro"],
        "facts": {
            "本人": "獨立設計並實作跨文件檢索流程。",
            "實作": "設計 Neo4j 圖結構、資料匯入與檢索流程。",
            "測試": "用先前回報的漏查案例評估，公開摘錄沒有提供評估數字。",
        },
        "limit": "不能把舊系統的使用規模算成新流程的採用成果。",
        "bullet": "Built a GraphRAG workflow with Neo4j to address cross-document retrieval gaps and evaluated it against previously reported failures.",
        "base": "r-corning-intro",
        "angle": "跨文件漏查",
    },
    "oia": {
        "name": "成大國際處 · LINE 聊天機器人",
        "ids": ["li-oia", "r-oia-users", "r-oia-role", "r-oia-future"],
        "facts": {
            "本人": "與國際處人員釐清需求，協調五位成員，安排系統設計與開發優先順序。",
            "團隊": "國際學生可經由國際處 LINE 帳號查詢校務資訊。",
            "採用": "服務涵蓋約 1,000 名註冊者。實際使用頻率與新功能採用數未知。",
            "開發中": "混合向量、BM25 和 Neo4j 的檢索仍屬下一版工作。",
        },
        "limit": "本人負責協調及技術方向，個別模組的程式作者與部署分工待核對。",
        "bullet": "Worked with university staff and coordinated five team members to turn service needs into system design and development priorities for a LINE chatbot.",
        "base": "r-oia-role",
        "angle": "校務查詢需求的優先順序",
    },
    "gdg": {
        "name": "成大 GDG · NLP 教學",
        "ids": ["r-gdg"],
        "facts": {
            "本人": "共同帶領教學，為至少 15 位成員設計 NLP、聊天機器人架構與 API 整合課程。",
            "團隊": "共同開發的聊天機器人在期末專案展示獲第三名。",
        },
        "limit": "課程包含 API 整合，不能藉此認定個人交付過正式 API 服務。",
        "bullet": "Co-led NLP training and developed a curriculum on chatbot architecture and API integration for 15+ members. The team placed third at the final showcase.",
        "base": "r-gdg",
        "angle": "從 NLP 教學銜接團隊實作",
    },
    "club": {
        "name": "府城球館 · 會員系統",
        "ids": ["f-engine", "f-registry", "f-features"],
        "facts": {
            "團隊": "系統涵蓋報名和匯出，公開摘要未列出個人分工。",
            "實作": "歷史架構將前端與 FastAPI 一同打包。",
            "部署": "摘要記載 v1.0.0 映像發布與當次正式站確認。",
        },
        "limit": "只有專案摘要。使用前須補上本人參與範圍與該版原始紀錄。",
        "angle": "球館系統的部署與回復",
    },
    "models": {
        "name": "Selfhost Models · 容器驗證",
        "ids": ["m-linux"],
        "facts": {"測試": "摘要記載原生 Linux Docker 下的兩種推論後端與故障恢復驗證。"},
        "limit": "本機驗證未證明正式上線、他人採用或個人分工。",
        "angle": "容器內的故障恢復驗證",
    },
}


def reviewed_sources(root=ROOT):
    """Project only pinned IDs. Fail closed on removal, ambiguous ID or text drift."""
    if root == ROOT and STANDALONE:
        if not SNAPSHOT.is_file() or SNAPSHOT.resolve() != SNAPSHOT:
            return {}
        frozen = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        accepted = {}
        for key, (fingerprint, level, tags) in (PASSAGES | ABSTRACTS).items():
            row = frozen.get(key, {})
            version = sha256(row.get("quote", "").encode()).hexdigest()
            if version.startswith(fingerprint):
                origin = ("Projects 編輯摘要" if key in ABSTRACTS else
                          "LinkedIn 公開摘錄" if key.startswith("li-") else "工程版公開摘錄")
                accepted[key] = dict(id=key, level=level, tags=tags.split(), quote=row["quote"],
                                     version=version, location=row["location"], origin=origin, where=row["where"])
        return accepted
    public = root / "projects-page"
    paths = [root / SOURCE, public / "editorial.json"]
    if any(not path.is_file() or path.resolve() != path for path in paths):
        return {}
    page, editor = (path.read_text(encoding="utf-8") for path in paths)
    accepted = {}
    for key, (fingerprint, level, tags) in (PASSAGES | ABSTRACTS).items():
        if editor.count(f'"{key}"') != 1:
            continue
        if key in PASSAGES:
            rows = re.findall(
                rf'<article id="{key}"><h3>[^<]+</h3><small>([^<]+)</small>'
                r'<blockquote lang="en">([^<]+)</blockquote></article>', page
            )
            if len(rows) != 1:
                continue
            location, text = rows[0]
            if not re.fullmatch(re.escape(level) + r' · 原文第 \d+(?:–\d+)? 行', location):
                continue
            quote = unescape(text)
            origin = "LinkedIn 公開摘錄" if key.startswith("li-") else "工程版公開摘錄"
            where = f"{SOURCE}#{key}"
        else:
            matching = [(i, m[1]) for i, line in enumerate(editor.splitlines(), 1)
                        if (m := re.fullmatch(rf'\s*"{key}"\s*:\s*"([^"]+)",?\s*', line))]
            if len(matching) != 1:
                continue
            line, quote = matching[0]
            origin, location = "Projects 編輯摘要", level
            where = f"projects-page/editorial.json#{key} · L{line}"
        version = sha256(quote.encode()).hexdigest()
        if version.startswith(fingerprint):
            accepted[key] = dict(id=key, level=level, tags=tags.split(), quote=quote,
                                 version=version, location=location, origin=origin, where=where)
    return accepted


def catalogue(root=ROOT):
    sources = reviewed_sources(root)
    cards = {}
    for ref, spec in PROJECTS.items():
        if all(key in sources for key in spec["ids"]):
            cards[ref] = {**spec, "id": ref, "sources": [sources[k] for k in spec["ids"]]}
    return cards


def resume_base(card, track, root=ROOT):
    """Compare against an exact public line only. Never send a resume to the UI."""
    if track == "product":
        path, line = PRODUCT, 32
        expected = r"\section*{Selected Projects}"
    else:
        path = ENGINEERING
        line = {"r-corning-intro": 12, "r-oia-role": 61, "r-gdg": 20}[card["base"]]
        source = next(s for s in card["sources"] if s["id"] == card["base"])
        expected = source["quote"].split(". ")[0].rstrip(".") + "."
    if root == ROOT and STANDALONE:
        return dict(where="Selected Projects · 新增" if track == "product" else source["where"],
                    before=expected if track == "engineering" else "",
                    version=sha256(expected.encode()).hexdigest())
    target = root / path
    if target.is_file() and target.resolve() == target:
        with target.open(encoding="utf-8") as stream:
            actual = next((row.strip() for i, row in enumerate(stream, 1) if i == line), None)
        if actual == expected:
            return dict(where=f"{path} · L{line}", before=actual if track != "product" else "",
                        version=sha256(actual.encode()).hexdigest())
    return None
