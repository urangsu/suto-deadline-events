"""Offline import, natural-key matching and evidence-based link selection.

No network or JavaScript execution. Saved public pages and MIA selection
captures are observations, never evidence of complete site coverage.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import unescape, escape
from pathlib import Path
import json
import re
import unicodedata
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

KST = ZoneInfo("Asia/Seoul")
BASE = {
    "suto": "https://www.suto.co.kr",
    "freeticket": "https://freeticket.co.kr",
    "moadeuk": "https://moadeuk.com",
    "eventskr": "https://events.kr",
    "eventhouse": "https://www.eventhouse.kr",
    "tipping": "https://www.tippingkorea.co.kr",
}
HOSTS = {urlsplit(v).hostname.removeprefix("www.") for v in BASE.values()}
DETAIL_ORDER = ("freeticket", "moadeuk", "eventskr", "eventhouse", "tipping", "suto")
ALIASES = {"k-water": "한국수자원공사", "현대자동차": "현대차", "한국전력공사": "한국전력"}
NON_ORGANIZERS = {
    "공공기관", "공기업", "정부기관", "지자체", "기타", "이벤트", "퀴즈", "설문",
    "미상", "미확인", "주최사 미확인", "프리티켓", "모아득", "슈퍼투데이", "이벤트코리아",
    "이벤트하우스", "티핑코리아", *BASE, *HOSTS,
}
UNKNOWN = "주최사 미확인"
URL_RE = re.compile(r'(?:https?://|(?<![\w/])www\.)[^\s<>"\x27]+', re.I)
DATE_RE = re.compile(r'(?:(?P<y>20\d{2})\s*(?:년|[./-])\s*)?(?P<m>\d{1,2})\s*(?:월|[./-])\s*(?P<d>\d{1,2})(?:\s*일)?')
FREETICKET_DUE_RE = re.compile(
    r"(\d+)월\s*(\d+)일(?:\s*\([일월화수목금토](?:요일)?\))?"
    r"(?:\s*(?:오전|오후|낮|밤)?\s*\d{1,2}(?:\s*시(?:\s*\d{1,2}분)?|:\d{2}))?\s*(?:마감|까지)"
)
TRACKING = {"fbclid", "igsh", "igshid", "gclid"}

def clean(value):
    return " ".join(str(value or "").split())

def norm(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", clean(value)).casefold())

def organizer_name(value):
    value = unicodedata.normalize("NFKC",clean(value)).strip("[] ")
    value = re.sub(r"^(?:주최자?|주관기관)\s*[:：]\s*", "", value).strip()
    if not value or norm(value) in {norm(tag) for tag in NON_ORGANIZERS}:
        return UNKNOWN
    return ALIASES.get(value.casefold(), value)

def title_parts(value, organizer=""):
    value = clean(value)
    organizer = organizer_name(organizer)
    while value:
        match = re.match(r"^\[([^\]]+)\]\s*(.*)$", value)
        if not match:
            break
        prefix = organizer_name(match[1])
        if prefix == UNKNOWN:
            value = match[2]
            continue
        if organizer == UNKNOWN:
            organizer = prefix
        if norm(prefix) != norm(organizer):
            break
        value = match[2]
    if organizer != UNKNOWN and value.startswith(organizer+" "):
        value = value[len(organizer):].strip()
    return organizer, value

def display_title(organizer, title):
    return f"[{organizer}] {title}" if organizer != UNKNOWN else title

def title_key(value):
    # Keep numbers, edition, platform, and actual participation type.
    value = re.sub(r"(?:\s+#?event|\s+이벤트)\s*$", "", clean(value), flags=re.I)
    return norm(value)

def safe_url(value, base=""):
    value = unescape(str(value or "")).strip().replace(r"\/", "/")
    value = value.rstrip(".,;!，。")
    while value.endswith(")") and value.count(")") > value.count("("):
        value = value[:-1]
    if value.startswith("www."):
        value = "https://"+value
    if not value or value.startswith(("#", "javascript:", "[non-http-url]")):
        return ""
    try:
        u = urlsplit(urljoin(base, value))
        if u.scheme not in ("https","http") or not u.hostname or u.username or u.password:
            return ""
        if any(c.isspace() for c in u.geturl()):
            return ""
        return u.geturl()
    except ValueError:
        return ""

def canonical(value):
    u = urlsplit(value)
    host = (u.hostname or "").lower().removeprefix("www.")
    # Preserve semantic query parameters and case-sensitive IDs.
    query = [(k,v) for k,v in parse_qsl(u.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING]
    if host == "youtu.be" and u.path.strip("/"):
        return "youtube.com/watch?v="+u.path.strip("/")
    if host in ("m.youtube.com", "youtube.com"):
        host = "youtube.com"
        if u.path == "/watch":
            video = dict(query).get("v")
            if video:
                return host+"/watch?v="+video
    return host + (u.path.rstrip("/") or "/") + ("?"+urlencode(sorted(query)) if query else "") + ("#"+u.fragment if u.fragment else "")

def kind_of(url):
    u = urlsplit(url)
    host = (u.hostname or "").lower().removeprefix("www.")
    path = u.path
    if host in HOSTS:
        return "aggregate"
    if host == "instagram.com":
        return "post" if re.match(r"^/(?:p|reel)/[^/]+",path) else ""
    if host in ("youtube.com","m.youtube.com"):
        return "post" if (path=="/watch" and dict(parse_qsl(u.query)).get("v")) or re.search(r"/(?:shorts|post|live)/[^/]+",path) else ""
    if host == "youtu.be":
        return "post" if path.strip("/") else ""
    if host in ("forms.gle","form.naver.com"):
        return "form" if path.strip("/") else ""
    if host=="naver.me":
        return "short" if path.strip("/") else ""
    if host=="docs.google.com":
        return "form" if re.search(r"/forms/(?:u/\d+/)?d/(?:e/)?[^/]+",path) and not path.endswith("/edit") else ""
    if host in ("blog.naver.com","m.blog.naver.com"):
        return "post" if re.search(r"/[^/]+/\d+",path) or dict(parse_qsl(u.query)).get("logNo") else ""
    if host in ("facebook.com","m.facebook.com"):
        return "post" if re.search(r"/(?:posts|reel|videos)/",path) or dict(parse_qsl(u.query)).get("story_fbid") else ""
    if re.search(r"\.(?:png|jpe?g|gif|webp|svg|css|js|pdf|zip)$",path,re.I) or re.search(r"/(?:login|privacy|terms|share)(?:[./]|$)",path,re.I):
        return ""
    return "other" if path.strip("/") or u.query else ""

def detail_rank(url):
    host = (urlsplit(safe_url(url)).hostname or "").removeprefix("www.")
    for rank, source in enumerate(DETAIL_ORDER):
        if host == urlsplit(BASE[source]).hostname.removeprefix("www."):
            return rank
    return len(DETAIL_ORDER)

@dataclass(frozen=True)
class Candidate:
    url: str
    kind: str
    role: str
    evidence: str

def extract_links(body, base=""):
    """Extract links from event-scoped content only; do not follow redirects."""
    soup = BeautifulSoup(body or "", "html.parser")
    for tag in soup.select("script,style,nav,footer,header"):
        tag.decompose()
    found = {}
    def add(raw, context):
        url = safe_url(raw, base)
        kind = kind_of(url) if url else ""
        context = clean(context)
        if not kind or kind == "aggregate" or re.search(r"개인정보|공유하기|광고|이용약관",context[:80]):
            return
        if kind in ("other","short") and not re.search(r"응모|신청|참여|설문|제출|투표|이벤트",context):
            return
        role = "auth" if re.search(r"인증|완료.*제출",context) and kind in ("form","other","short") else "entry"
        item = Candidate(url,kind,role,context[:160])
        key = canonical(url)
        old = found.get(key)
        if not old or (old.role!="auth" and role=="auth"):
            found[key]=item
    for tag in soup.find_all(True):
        for attr in ("href","data-url","data-href","data-link"):
            if tag.has_attr(attr):
                label = clean(tag.get_text(" ",strip=True))
                prev = tag.previous_sibling
                # A nearby label is useful, but not the entire parent document.
                context = (str(prev)[-100:]+" " if isinstance(prev,str) else "")+label
                add(tag[attr],context)
        onclick = str(tag.get("onclick",""))
        for match in URL_RE.finditer(unescape(onclick).replace(r"\/","/")):
            add(match.group(),tag.get_text(" ",strip=True))
    text = soup.get_text("\n",strip=True)
    # Plain URLs may include escaped HTML entities or JSON slash escapes.
    text = unescape(text).replace(r"\/","/")
    for match in URL_RE.finditer(text):
        add(match.group(),text[max(0,match.start()-100):match.start()])
    return tuple(found.values())

def deadline(value, captured=None):
    """Parse a scoped date/period label; relative dates require capture date."""
    value = clean(value)
    m = re.fullmatch(r"D\s*-\s*(\d+)",value,re.I)
    if m:
        return captured+timedelta(days=int(m[1])) if captured else None
    if value.upper() in ("D-DAY","오늘","마감오늘","오늘마감","오늘 마감"):
        return captured
    matches = list(DATE_RE.finditer(value))
    if not matches:
        return None
    first,last=matches[0],matches[-1]
    if not last["y"] and not first["y"] and captured is None:
        return None
    year=int(last["y"] or first["y"] or captured.year)
    if len(matches)>1 and not last["y"] and int(last["m"])<int(first["m"]):
        year+=1
    elif len(matches)==1 and not last["y"] and captured and captured.month==12 and int(last["m"])==1:
        year+=1
    try:
        return date(year,int(last["m"]),int(last["d"]))
    except ValueError:
        return None

def time_hint(body):
    # Only time explicitly linked to a participation/deadline phrase.
    m = re.search(r"(?:참여\s*기간|응모\s*기간|마감|이벤트\s*기간)[^✅\n]{0,85}?((?:오전|오후|낮|밤)\s*\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?|\d{1,2}:\d{2})",body or "")
    return clean(m[1]) if m else ""

@dataclass
class Record:
    source: str
    due: date
    organizer: str
    title: str
    platform: str = "미확인"
    kind: str = "미확인"
    prize: str = "미확인"
    fallback: str = ""
    candidates: tuple = ()
    body: str = ""
    deadline_time: str = ""
    refs: list = field(default_factory=list)
    tracking: tuple = ("",)*6
    legacy: list | None = None
    review: list = field(default_factory=list)

    @property
    def key(self):
        return (self.due,norm(self.organizer),title_key(self.title))

    def choose(self):
        items = {canonical(c.url):c for c in self.candidates}
        posts = [c for c in items.values() if c.kind=="post"]
        entries = [c for c in items.values() if c.role=="entry"]
        # Prefer first participation step for comment/follow + verification.
        social = bool(re.search(r"댓글|팔로우|구독|좋아요",self.kind+" "+self.body))
        pool = posts if social and posts else entries
        if len(pool)==1:
            return pool[0].url,"B: 공고 본문 원본 후보 (직접 열람 미검증)"
        return self.fallback, ("D: 기존 상세 주소 유지" if self.fallback else "E: 원본/상세 주소 미확보")

    def note(self):
        _,grade=self.choose()
        parts=[grade, "출처: "+", ".join(dict.fromkeys([self.source]+self.refs))]
        if self.deadline_time: parts.append("마감 시각(원문): "+self.deadline_time)
        if self.fallback: parts.append("기존 상세: "+self.fallback)
        for c in self.candidates:
            parts.append(("인증" if c.role=="auth" else "참여 후보")+" 링크: "+c.url)
        parts.extend(self.review)
        return "\n".join(parts)

class ExportRow(list):
    def __init__(self,row,note="",detail=""):
        super().__init__(row)
        self.note=note
        self.detail=detail

def as_row(record):
    row = list(record.legacy) if record.legacy else [record.due.isoformat(),record.platform,record.kind,"",record.prize,"","","",""]+[""]*8
    row[:6]=[record.due.isoformat(),record.platform,record.kind,display_title(record.organizer, record.title),record.prize,record.choose()[0]]
    row[9:13]=record.tracking[:4]
    row[15:17]=record.tracking[4:]
    return ExportRow(row,record.note(),record.fallback)

def from_suto(row):
    host,title=title_parts(row[3])
    return Record("suto",date.fromisoformat(row[0]),host,title,row[1],row[2],row[4],row[5],tracking=tuple(row[9:13]+row[15:17]),legacy=list(row))

def compatible(a,b):
    if a.key!=b.key or a.organizer==UNKNOWN or not a.key[2]:
        return False
    if a.deadline_time and b.deadline_time and a.deadline_time!=b.deadline_time:
        return False
    # Generic titles are not sufficient when explicit participation methods conflict.
    method=lambda r: {k for k,pattern in (("survey",r"설문|만족도"),("quiz",r"퀴즈"),("comment",r"댓글"),("vote",r"투표")) if re.search(pattern,r.kind+" "+r.title)}
    x,y=method(a),method(b)
    if x and y and x.isdisjoint(y):
        return False
    if any(x and y and x!=y for x,y in zip(a.tracking,b.tracking)):
        return False
    # A same-source pair with distinct detail URLs can be two real events.
    if a.source==b.source and a.fallback and b.fallback and canonical(a.fallback)!=canonical(b.fallback):
        return False
    for kind in ("post","form"):
        x={canonical(c.url) for c in a.candidates if c.kind==kind and c.role=="entry"}
        y={canonical(c.url) for c in b.candidates if c.kind==kind and c.role=="entry"}
        if x and y and x.isdisjoint(y):
            return False
    return True

def merge_records(records):
    """Stable order, conservative exact natural key, no fuzzy auto deletion."""
    groups={}
    result=[]
    for r in records:
        matches=[i for i in groups.get(r.key,[]) if compatible(result[i],r)]
        if len(matches)!=1:
            if groups.get(r.key):
                r.review.append("중복 검토 필요: 주최사/제목/마감일 동일 후보")
            groups.setdefault(r.key,[]).append(len(result))
            result.append(r)
            continue
        a=result[matches[0]]
        if a.prize in ("","미확인") and r.prize not in ("","미확인"): a.prize=r.prize
        if a.platform in ("","미확인"): a.platform=r.platform
        if a.kind in ("","미확인"): a.kind=r.kind
        previous = a.fallback
        if r.fallback and (not previous or detail_rank(r.fallback) < detail_rank(previous)):
            a.fallback = r.fallback
            if previous:
                a.refs.append(previous)
        a.candidates=tuple({canonical(c.url):c for c in a.candidates+r.candidates}.values())
        a.body=clean(a.body+" "+r.body)
        a.deadline_time=a.deadline_time or r.deadline_time
        a.tracking=tuple(x or y for x,y in zip(a.tracking,r.tracking))
        a.refs.extend([r.source]+([r.fallback] if r.fallback else [])+r.refs)
        a.review.extend(r.review)
    return result

def node_text(node):
    return clean(node.get_text(" ",strip=True)) if node else ""

def detail_link(raw,base):
    url=safe_url(raw,base)
    if not url: return ""
    u=urlsplit(url)
    if not u.query and u.path.endswith(("/event.php","/event_outlink.php","/fgo.php","/index.php")):
        return ""  # MIA captures redact query parameters; do not invent them.
    return url

def make(source,due,host,title,kind="",prize="",fallback="",platform="",body="",refs=()):
    if not due or not clean(title): return None
    host,title=title_parts(title,host)
    text=BeautifulSoup(body or "","html.parser").get_text(" ",strip=True)
    # Prefer an explicit prize heading, not incidental phrases like 경품 응모.
    match=re.search(r"(?:이벤트\s*경품\s*[:：-]?|경품\s*[:：-])\s*(.+?)(?=\s*[✅✔※]|\s*(?:당첨자\s*발표|이벤트\s*기간|참여\s*기간|유의사항)\b|$)",text)
    if match and clean(match[1]):
        prize=clean(match[1])
    if not title: return None
    return Record(source,due,host,title,platform or "미확인",kind or "미확인",prize or "미확인",fallback,extract_links(body,fallback or BASE[source]),clean(BeautifulSoup(body or "","html.parser").get_text(" ",strip=True)),time_hint(BeautifulSoup(body or "","html.parser").get_text("\n",strip=True)),list(refs))

def import_html(html,source_url="",captured=None):
    """Read saved public HTML. No fetching or simulated participation."""
    soup=BeautifulSoup(html,"html.parser")
    result=[]
    def append(r):
        if r: result.append(r)
    if soup.select_one(".desc-section") and soup.select_one(".event-header h1"):
        body=soup.select_one(".desc-section")
        host=next((node_text(x.select_one("dd")) for x in soup.select(".event-fact") if node_text(x.select_one("dt"))=="주최"),"")
        meta=soup.select_one(".event-meta .bi-calendar-event")
        category=soup.select_one(".event-meta .bi-tag")
        append(make("eventskr",deadline(node_text(meta.parent) if meta else "",captured),host,node_text(soup.select_one(".event-header h1")),node_text(category.parent) if category else "",fallback=detail_link(source_url,BASE["eventskr"]),body=str(body)))
    for tr in soup.select("tr.event-list-row"):
        title=tr.select_one(".event-title-text"); prize=tr.select_one(".event-prize"); link=tr.select_one("a.event-list-link[href]")
        due = deadline(node_text(tr.select_one(".deadline-badge")),captured)
        mobile = deadline(node_text(tr.select_one(".event-mobile-deadline")).split("(")[0],captured)
        append(make("eventskr",mobile or due,node_text(tr.select_one(".event-host")),(title.get("title") or node_text(title)) if title else "",node_text(tr.select_one(".event-category-cell")),clean(prize.get("data-bs-original-title") or node_text(prize)) if prize else "",detail_link(link["href"],BASE["eventskr"]) if link else ""))
    for tr in soup.select(".list_row.eh-news-row"):
        title=tr.select_one(".list_subject")
        if not title: continue
        host=node_text(title.select_one(".eh-company-desktop strong"))
        mob=title.select_one(".eh-company-mobile[title]")
        host=host or (mob.get("title","") if mob else "")
        title_copy=BeautifulSoup(str(title),"html.parser")
        for x in title_copy.select(".eh-company-desktop,.eh-company-mobile,sup,img"): x.decompose()
        link=tr.select_one("a.eh-list-entry-link[href]")
        body=tr.select_one(".eh-event-content")
        append(make("eventhouse",deadline(node_text(tr.select_one(".list_day .eh-list-dday-hover, .list_day")),captured),host,node_text(title_copy),node_text(tr.select_one(".list_cates")),node_text(tr.select_one(".list_gift")),detail_link(link["href"],BASE["eventhouse"]) if link else "",body=str(body) if body else ""))
    for tr in soup.select(".cm-bbs-list-row-new-style"):
        if "이벤트" not in node_text(tr.select_one(".bbs-category")): continue
        title=tr.select_one(".bbs-title h5"); host=tr.select_one(".bbs-title .txt")
        link=tr.select_one(".bbs-title a[href]")
        append(make("tipping",deadline(node_text(tr.select_one(".bbs-date span")),captured),node_text(host),node_text(title),node_text(tr.select_one(".bbs-category")),", ".join(node_text(x) for x in tr.select(".keywrod") if not re.search(r"\d+\s*명",node_text(x))),detail_link(link["href"],BASE["tipping"]) if link else ""))
    # Only associate a modal with a list row when the host/title/date agree.
    modal=soup.select_one("#quickBannerViewCon")
    if modal:
        body=modal.select_one(".text-view-textarea")
        title=node_text(modal.select_one(".quick-banner-view-tit"))
        host=next((node_text(x) for x in modal.select("font") if node_text(x).startswith("주최자")),"")
        period=next((node_text(x) for x in modal.select("span") if "~" in node_text(x) and DATE_RE.search(node_text(x))),"")
        append(make("tipping",deadline(period,captured),host,title,prize=", ".join(node_text(x) for x in modal.select(".keyword-item") if not re.search(r"\d+\s*명",node_text(x))),body=str(body) if body else ""))
    return result

def import_capture(data):
    """MIA selected fragments: no assumption that unselected rows are present."""
    source_url=data.get("page",{}).get("url","")
    stamp=data.get("capturedAt","")
    captured=datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(KST).date() if stamp else None
    selections=data.get("selections",[])
    def pick(cls):
        return next((s for s in selections if cls in s.get("element",{}).get("attrs",{}).get("class","").split()),None)
    def value(s): return clean(s.get("text","")) if s else ""
    def scoped_body(s):
        if not s: return ""
        # Capture text plus observed attributes inside the selected content only.
        fragments=[escape(s.get("text",""))]
        for node in s.get("domSample",{}).get("nodes",[]):
            attrs=node.get("a",{})
            keep={k:str(v) for k,v in attrs.items()
                  if k in ("href","data-url","data-href","data-link","onclick") and isinstance(v,str)}
            if keep:
                rendered=" ".join(k+'="'+escape(v,quote=True)+'"' for k,v in keep.items())
                fragments.append("<a "+rendered+">"+escape(node.get("v",""))+"</a>")
        return "<div>"+"<br>".join(fragments)+"</div>"
    result=[]
    host=urlsplit(source_url).hostname or ""
    if host.removeprefix("www.")=="freeticket.co.kr":
        for s in selections:
            nodes=s.get("domSample",{}).get("nodes",[])
            for i,card in enumerate(nodes):
                attrs=card.get("a",{})
                if card.get("t")!="article" or not attrs.get("data-deal"): continue
                part=[]
                for n in nodes[i+1:]:
                    if n.get("d",0)<=card.get("d",0): break
                    part.append(n)
                def field(cls):
                    return next((n for n in part if cls in n.get("a",{}).get("class","").split()),{})
                org=field("organizer").get("v","")
                benefit=field("benefit")
                gift=next((n for n in part if benefit and n.get("p")==benefit.get("i") and n.get("t")=="a"),{})
                step=field("row-steps").get("v","")
                url=safe_url(gift.get("a",{}).get("href",""))
                if not org or not step or not gift.get("v") or not url.startswith("https://freeticket.co.kr/deal/"): continue
                try:
                    end=datetime.fromisoformat(attrs["data-ends"].replace("Z","+00:00"))
                    if end.tzinfo is None: continue
                    due=(end.astimezone(KST)-timedelta(microseconds=1)).date()
                except (KeyError,ValueError): continue
                dates=[(int(m),int(d)) for n in part
                       for m,d in FREETICKET_DUE_RE.findall(n.get("v",""))]
                if dates!=[(due.month,due.day)]: continue
                kind=next((k for k in ("설문","회원가입","방문","댓글") if k in step),"기타")
                platform="전시장" if "전시장" in step else "홈페이지" if "홈페이지" in step else UNKNOWN
                r=make("freeticket",due,org,step,kind,gift["v"],url,platform=platform)
                if r: result.append(r)
    elif host=="events.kr" and "/event.php" in source_url:
        title=next((value(s) for s in selections if s["element"]["tag"]=="h1"),"")
        org=next((re.sub(r"^주최\s*","",value(s)) for s in selections if "event-fact" in s["element"]["attrs"].get("class","") and value(s).startswith("주최")),"")
        period=next((value(s) for s in selections if any("bi-calendar-event" in n.get("a",{}).get("class","") for n in s.get("domSample",{}).get("nodes",[]))),"")
        body=scoped_body(pick("desc-section"))
        platform=next((value(s) for s in selections if value(s) in ("인스타그램","유튜브","네이버 블로그","홈페이지","페이스북")),"")
        category=next((value(s) for s in selections if any("bi-tag" in n.get("a",{}).get("class","") for n in s.get("domSample",{}).get("nodes",[]))),"")
        r=make("eventskr",deadline(period,captured),org,title,kind=category,platform=platform,body=body,fallback=detail_link(source_url,BASE["eventskr"]),refs=(source_url,))
        if r: result.append(r)
    elif host=="events.kr":
        # Reconstruct only selected event rows; MIA may redact detail query.
        for s in selections:
            if "event-list-row" not in s.get("element",{}).get("attrs",{}).get("class","").split():
                continue
            nodes=s.get("domSample",{}).get("nodes",[])
            def fragment(cls):
                return next((n for n in nodes if cls in n.get("a",{}).get("class","").split()),{})
            prize=fragment("event-prize")
            r=make("eventskr",deadline(fragment("deadline-badge").get("v",""),captured),
                   fragment("event-host").get("v",""),fragment("event-title-text").get("v",""),
                   fragment("category-badge").get("v",""),prize.get("a",{}).get("data-bs-original-title",""),
                   detail_link(fragment("event-list-link").get("a",{}).get("href",""),BASE["eventskr"]),
                   refs=(source_url,))
            if r: result.append(r)
    elif host.endswith("tippingkorea.co.kr"):
        body=scoped_body(pick("text-view-textarea"));title=value(pick("quick-banner-view-tit"))
        org=next((value(s) for s in selections if value(s).startswith("주최자") and len(value(s))<120),"")
        period=next((value(s) for s in selections if s["element"]["tag"]=="span" and "~" in value(s) and DATE_RE.search(value(s))),"")
        prize=", ".join(value(s) for s in selections if "keyword-item" in s["element"]["attrs"].get("class","").split() and not re.search(r"\d+\s*명",value(s)))
        r=make("tipping",deadline(period,captured),org,title,prize=prize,body=body,refs=(source_url,))
        if r: result.append(r)
    elif host.endswith("eventhouse.kr") and "/sites/" in source_url:
        title=pick("list_subject")
        org=value(pick("eh-company-name-text"))
        if not org:
            org=next((n["a"]["title"] for n in (title or {}).get("domSample",{}).get("nodes",[]) if "eh-company-mobile" in n.get("a",{}).get("class","") and n["a"].get("title")),"")
        text=next((n.get("v","") for n in (title or {}).get("domSample",{}).get("nodes",[]) if "list_subject" in n.get("a",{}).get("class","")), "")
        platform=value(pick("eh-company-platform"))
        r=make("eventhouse",deadline(value(pick("eh-list-dday-hover")),captured),org,text,value(pick("list_cates")),value(pick("list_gift")),platform=platform,refs=(source_url,))
        if r: result.append(r)
    return result

def read_saved(path,captured=None):
    path=Path(path)
    if path.suffix.lower()==".json":
        return import_capture(json.loads(path.read_text(encoding="utf-8-sig")))
    raw=path.read_text(encoding="utf-8-sig",errors="replace")
    saved=re.search(r"saved from url=\(\d+\)(https?://[^\s]+)",raw[:4096])
    url=unescape(saved[1]) if saved else ""
    if url and (urlsplit(url).hostname or "").removeprefix("www.")=="suto.co.kr":
        # Keep the original strict page validator for saved SUTO pages.
        from auto_deadline import parse_page,source_params,page_number
        params=source_params(url); days=params.get("event_date",[])
        if captured is None or len(days)!=1: return []
        target=date.fromisoformat(days[0])
        p=parse_page(raw,url,target,captured,page_number(params))
        return [from_suto(row) for row in p.rows.values()]
    if captured and 'giveaway-results' in raw:
        from public_moadeuk import parse_cards
        return parse_cards(raw,date.min,date.max,captured)
    return import_html(raw,url,captured)


def combine_imports(results, records, start, end, messages=()):
    """Merge offline observations into dated legacy results, preserving coverage.

    Offline fragments never prove a complete site/date traversal.
    """
    grouped = {}
    for r in records:
        if start <= r.due <= end:
            grouped.setdefault(r.due.isoformat(),[]).append(r)
    output=[]
    for rows,status in results:
        day=status[0]
        if day not in grouped:
            # No selected-date observation is not an empty-list confirmation.
            new=list(status)
            if messages:
                new[-1]=" / ".join(filter(None,[new[-1],*messages]))
            output.append(({key:as_row(from_suto(row)) for key,row in rows.items()},new))
            continue
        merged=merge_records([from_suto(row) for row in rows.values()]+grouped[day])
        new=list(status)
        if new[1]!="사용자 중지":
            new[1]="부분 수집/검증 필요"
        new[2]=len(merged)
        new[-1]=" / ".join(filter(None,[new[-1],f"저장 자료 {len(grouped[day])}건 / 중복 통합 {len(rows)+len(grouped[day])-len(merged)}건 / 통합 {len(merged)}건 (전체 범위·원문 미검증)",*messages]))
        # Enumeration is a transient storage key, not event identity.
        output.append(({i:as_row(r) for i,r in enumerate(merged)},new))
    return output
