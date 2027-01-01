"""Conservative, offline segmentation of pasted job descriptions.

Only literal headings and words affect classification. The caller retains the
whole original posting. An unknown row is available for manual classification.
"""

import re
import unicodedata


def _rx(pattern):
    return re.compile(pattern, re.IGNORECASE)


# Headings apply until the next heading. Ignore informational sections rather
# than matching their marketing copy against a candidate's credentials.
_HEADINGS = {
    "task": _rx(
        r"工作(?:內容|職責|項目|範圍|任務)|主要(?:職責|任務|工作)|職務(?:內容|說明)|職責|任務|"
        r"你(?:會|將)(?:做什麼|負責)|(?:key |main |your |job |role )?(?:responsibilities|duties|tasks)|"
        r"what you(?:'ll| will) (?:do|work on)|your impact|the role|about the role|job description"
    ),
    "must": _rx(
        r"(?:應徵|申請|資格|必備|必要|基本|最低|任職|專業|職缺|工作|其他)(?:條件|資格|要求|技能|能力)|"
        r"必備|必要|條件要求|技術要求|工作技能|硬條件|要求|"
        r"(?:(?:basic|minimum|required|essential|mandatory|core|technical|job|key) )?"
        r"(?:requirements?|qualifications?|skills|criteria|experience)|"
        r"must(?:[ -]haves?)?|required|mandatory|what you(?:'ll| will) need|what you bring|what we(?:'re| are) looking for"
    ),
    "plus": _rx(
        r"(?:加分|優先|優先考慮|額外加分|理想)(?:條件|資格|項目|技能|能力|要求|經驗)?|"
        r"(?:(?:preferred|optional|additional|desired|bonus|desirable|nice[ -]to[ -]haves?)"
        r"(?: qualifications?| requirements?| skills| experience| points)?|a plus|pluses)"
    ),
    "skip": _rx(
        r"關於(?:公司|我們|團隊)|(?:公司|團隊|企業)(?:簡介|介紹|福利|文化)|福利(?:制度|待遇)?|"
        r"薪資(?:待遇|福利)?|聯絡(?:資訊|方式)|應徵方式|申請方式|招募流程|"
        r"about (?:us|the company|the team)|who we are|company (?:overview|profile)|"
        r"benefits(?: and perks)?|perks(?: and benefits)?|compensation(?: and benefits)?|"
        r"what we offer|why join us|how to apply|equal opportunity|application process"
    ),
}
_BULLET = _rx(r"^(?:[-*–—‧►▸#>]+|[（(]?\d{1,3}[）)．、]|[一二三四五六七八九十]、|\d{1,3}\.(?=\s|[一-鿿]))\s*")
_INLINE = _rx(r"^(?:【([^】]{1,48})】|\[([^\]]{1,48})\]|([^：:]{1,48})[：:]|(.{1,48}?) [–—-] )")
_SPLIT = _rx(
    r"[•●▪◆；;]+|(?<=。)|(?<=[a-z]{2}\.)\s+(?=(?-i:[A-Z]))|"
    r"[,，]\s*(?=(?:但|且)?(?:必須|須|需(?!求)|加分|必備|不需|無需|無經驗可)|(?:but |and )?(?:must |no |preferred:|required:))|"
    r"(?<=[ \t])(?=(?:工作內容|必備條件|加分條件|必備|加分|requirements|responsibilities|preferred qualifications)[：:])"
)
_NOISE = _rx(
    r"^(?:https?://|www\.|[<>{}\x23]*$|(?:我們(?:公司|團隊)?|本公司)(?:成立|創立|是|提供|致力)|"
    r"we (?:are (?:a|an|hiring)|offer|provide)\b)|"
    r"忽略.{0,25}(?:指令|指示|規則|提示|前文)|(?:設為|改為|設成|標記|標為).{0,8}已投|"
    r"\b(?:ignore|disregard|override)\b.{0,40}\b(?:instructions?|prompts?|rules?)\b|"
    r"\b(?:mark|set)\b.{0,30}\b(?:applied|submitted)\b|^(?:system|assistant|developer)\s*:"
)
_PREFERRED = _rx(
    r"加分|尤佳|為佳|優先考慮|者優先|更佳|更好|佳者|者佳|"
    r"\b(?:preferred|preferably|desirable|a plus|a bonus|nice[ -]to[ -]have|ideally|advantageous)\b"
)
_NEGATED = _rx(
    r"不(?:需|須|要求|限|拘|強制|強求|一定|必)|非(?:必要|必須|必需|必備|硬性)|無(?:須|需|限制)|"
    r"免經驗|無經驗(?:可|亦可)|新鮮人(?:可|亦可)|"
    r"\b(?:(?:not|isn['’]t|aren['’]t) (?:strictly )?(?:required|necessary|mandatory|essential|a requirement)|"
    r"without (?:prior )?experience|"
    r"no (?:prior )?(?:experience|degree|requirement|need)|no .{1,36} required|optional|not a must)\b"
)
_SPONSOR = _rx(
    r"(?:不提供|無法提供).{0,12}(?:簽證|工作許可)|"
    r"\bsponsorship (?:is |will be )?(?:not (?:available|provided|offered)|unavailable)\b|"
    r"\b(?:no|without|cannot|unable to|do not|will not)\b.{0,24}\bsponsor(?:ship)?\b"
)
_REQUIRED = _rx(
    r"^(?:但|且|應徵者|申請人|候選人|你)?(?:須|需(?!求)|必須|必需|應具備)|必備|硬性(?:要求|條件)|"
    r"\b(?:must|required|mandatory|essential|requires?)\b"
)
_DURATION = _rx(
    r"(?<!\d)(?:\d{1,2}(?:\.\d)?|[一二三四五六七八九十兩半]{1,3})\s*+\+?\s*+(?:年|years?\b|yrs?\b)|年資"
)
_IMPLICIT = _rx(
    r"^(?:熟悉|具備|具有|精通|至少|擅長|能夠|即日|(?:學士|碩士|博士|大學)(?:以上|學位|畢業)|"
    r"(?:工作地點|到職日|上班地點|學歷|年資|語言能力)\s*[:：])|"
    r"^(?:at least|minimum of|proficien(?:t|cy) in|experience (?:in|with)|fluency in|ability to|"
    r"(?:bachelor|master)(?:'s)? degree|fluent (?:in )?(?:english|mandarin|chinese))\b"
)
_TASK = _rx(
    r"^(?:負責|開發|建置|打造|設計|協調|規劃|維護|執行|帶領|協助|管理|優化|分析|整合|參與|推動|實作)|"
    r"^(?:build|create|design|develop|implement|deliver|manage|maintain|own|coordinate|support|"
    r"collaborate|work with|drive|lead|evaluate|integrate|you (?:will|are responsible for))\b"
)

# A portfolio match cannot settle a person's legal, timing or other eligibility.
_GATES = (
    ("工作資格", _rx(r"工作許可|工作權|合法.{0,6}工作|居留|簽證|國籍|公民|戶籍|"
                  r"\b(?:visa|sponsorship|citizen\w*|residen(?:cy|t)|work permits?|work authori[sz]ation|"
                  r"(?:right|authori[sz]ed|eligible|eligibility) to work)\b")),
    ("到職時程", _rx(r"到職|報到|入職|可開始|開始上班|畢業(?:前|後|時間|日期|年度|年份)|"
                  r"\b(?:start(?:ing)? (?:by|on|within|in|date|immediately)|available (?:by|from)|notice period)\b")),
    ("學歷", _rx(r"學歷|學位|學士|碩士|博士|在學|在校生|應屆|畢業|大專|大學|科系|"
                 r"\b(?:degree|bachelor\w*|master\w*|ph\.?d|university|graduat\w*|student|enrolled|b\.?s\.?|m\.?s\.?)\b")),
    ("工作地點", _rx(r"工作地點|上班地點|駐點|常駐|到辦公室|進辦公室|現場辦公|實體辦公|到班|居住|出差|搬遷|"
                   r"\b(?:based in|located in|on[ -]?site|in[ -]office|relocat\w*|travel|commut\w*|hybrid work)\b")),
    ("語言能力", _rx(r"[中英日韓德法西]文|[英日韓德法西華國]語|多益|雅思|雙語|"
                   r"\b(?:english|mandarin|chinese|japanese|korean|german|french|toeic|toefl|ielts|jlpt|bilingual)\b")),
    ("工時安排", _rx(r"輪班|排班|值班|夜班|每週|每周|工時|時區|全職|兼職|"
                   r"\b(?:time zone|on[ -]call|shifts?|full[ -]time|part[ -]time|hours (?:per|a) week)\b")),
    ("證照", _rx(r"證照|執照|資格證|持有.{0,12}證書|\b(?:certification|certified|licen[cs]e)\b")),
)


def _heading(prefix: str) -> str:
    label = prefix.strip(" *#\t:：。").replace("’", "'")
    return next((key for key, regex in _HEADINGS.items() if regex.fullmatch(label)), "")


def _kind(line: str, section: str) -> str:
    if _PREFERRED.search(line):
        return "plus"
    if _SPONSOR.search(line):
        return "must"
    if _NEGATED.search(line):
        return "unknown"
    if _REQUIRED.search(line):
        return "must"
    if section:
        return section
    if _TASK.search(line):
        return "task"
    if _IMPLICIT.search(line) or _DURATION.search(line):
        return "must"
    return "unknown"


def _clauses(line: str, section: str):
    """Split explicitly contrasting clauses, not 'Python, SQL or Go' lists."""
    boundary = max(line.rfind(","), line.rfind("，"))
    if boundary > 0:
        left, right = line[:boundary].strip(), line[boundary + 1:].strip()
        if left and (section == "must" or _REQUIRED.search(left)) and not _PREFERRED.search(left):
            if _PREFERRED.search(right) and not _PREFERRED.match(right) and not right.startswith("但"):
                return left, right
    return (line,)


def _gate(line: str) -> str:
    if _SPONSOR.search(line):
        return "工作資格"
    if _DURATION.search(line):
        return "經驗年限"
    return next((name for name, regex in _GATES if regex.search(line)), "")


def parse_requirements(text: str) -> list[dict[str, str]]:
    """Return ordered clauses without rewriting the wording of a requirement."""
    rows = []
    section = ""
    for raw in text.splitlines():
        for piece in _SPLIT.split(raw):
            line = _BULLET.sub("", piece.strip(), count=1).strip()
            if not line:
                continue
            heading = _heading(line) if len(line) <= 48 else ""
            if heading:
                section = heading
                continue
            prefix = _INLINE.match(line)
            if prefix and (heading := _heading(prefix[prefix.lastindex])):
                section = heading
                line = _BULLET.sub("", line[prefix.end():].strip(), count=1).strip()
            if not line or section == "skip":
                continue
            for clause in _clauses(line, section):
                normalized = unicodedata.normalize("NFKC", clause)
                if _NOISE.search(normalized):
                    continue
                kind = _kind(normalized, section)
                gate = _gate(normalized) if kind == "must" else ""
                rows.append({"text": clause, "kind": kind, "gate": gate})
    return rows
