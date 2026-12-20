"""
Multi-Source Movie & TV Show Story Browser & Resource Library.
Searches and extracts clean chronological storylines, premises, character rosters,
and episode arcs across public film/TV databases and recap wikis:
  1. Wikipedia (English + Regional Film Wikis: Plot / Synopsis / Episodes sections only)
  2. TVMaze API (TV Shows, Web Series, & Episode-by-Episode Summaries)
  3. IMDb Public Suggestion & Plot Summary Pages
  4. Curated Film/TV Web Resources via DuckDuckGo (`ddgs`) + Clean HTML Story Extractor
     (Fandom Wikis, AsianWiki, MyDramaList, TheMovieSpoiler, ScreenRant, Collider,
      RottenTomatoes, 123Telugu, OTTPlay, BollywoodHungama, TMDB)
  5. Apple iTunes Store Movie/TV API Fallback

Explicitly strips actor bios, box-office stats, and production credits so only
authentic narrative plot beats and character roles reach the AI Director.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import difflib
from html import unescape
from html.parser import HTMLParser
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("video_editor.story_browser")

# Curated external story & recap websites organized by media category
STORY_SOURCE_LIBRARY: Dict[str, List[str]] = {
    "general_movies": [
        "en.wikipedia.org",
        "www.imdb.com",
        "www.rottentomatoes.com",
        "www.themoviedb.org",
        "themoviespoiler.com",
        "screenrant.com",
        "collider.com",
    ],
    "tv_shows_and_series": [
        "api.tvmaze.com",
        "en.wikipedia.org",
        "www.imdb.com",
        "fandom.com",
        "decider.com",
    ],
    "korean_and_asian": [
        "asianwiki.com",
        "mydramalist.com",
        "en.wikipedia.org",
        "www.imdb.com",
    ],
    "indian_regional": [
        "en.wikipedia.org",
        "te.wikipedia.org",
        "hi.wikipedia.org",
        "ta.wikipedia.org",
        "www.123telugu.com",
        "www.ottplay.com",
        "www.bollywoodhungama.com",
        "www.filmibeat.com",
    ],
}

_STORY_CACHE: Dict[str, Dict[str, Any]] = {}
_BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
_WIKI_UA = "CineCutStudio/1.0 (https://cinecut.app; support@cinecut.app)"

_RELEASE_TAG_RE = re.compile(
    r"(?:^|[\s._\-\[\(]+)(?:19\d\d|20\d\d|2160p|1080p|720p|480p|360p|4k|uhd|hdr\d*|hdrip|webrip|web[\-\s]?dl|bluray|blu[\-\s]?ray|brrip|dvdrip|camrip|predvd|hq|hd|x264|x265|hevc|h\.?264|h\.?265|10bit|aac|ac3|dd\+?\d*|ddp\d*|atmos|\d+kbps|\d+(?:\.\d+)?gb|\d+mb|esub|esubs|msub|subbed|dubbed|dual[\-\s]?audio|multi[\-\s]?audio|proper|uncut|unrated|extended|remastered|full[\-\s]?movie|telugu|tamil|hindi|malayalam|kannada|english)(?=$|[\s._\-\]\)]+)",
    re.IGNORECASE,
)


def clean_movie_title(raw_title: str) -> Tuple[str, str]:
    """
    Strips release/filename metadata (e.g. 'John_Doe_2026_720p_Telugu_HQ_HDRip_-_x265...')
    into `(clean_title, extracted_year)` for accurate web story lookup and crisp narration.
    """
    raw = str(raw_title or "").strip()
    if not raw:
        return "", ""
    raw = re.sub(r"\.(?:mp4|mkv|mov|webm|avi|m4v)$", "", raw, flags=re.IGNORECASE)
    # Strip internal cache prefixes like url_rev_1234abcd_
    raw = re.sub(r"^url_[a-z]{3}_[0-9a-f]{6,16}_", "", raw, flags=re.IGNORECASE)
    raw_sp = re.sub(r"[_\.]+", " ", raw)
    raw_sp = re.sub(r"[\[\(\{][^\]\)\}]{2,40}[\]\)\}]", lambda m: (" " + m.group(0) + " ") if re.search(r"\b(?:19|20)\d\d\b", m.group(0)) else " ", raw_sp)
    m_yr = re.search(r"\b((?:19|20)\d{2})\b", raw_sp)
    extracted_year = m_yr.group(1) if m_yr else ""
    m_cut = _RELEASE_TAG_RE.search(raw_sp)
    core = raw_sp[:m_cut.start()] if (m_cut and m_cut.start() >= 2) else raw_sp
    core = re.sub(r"[\-\|/:]+$", "", core).strip()
    core = re.sub(r"\s+", " ", core).strip()
    return (core or raw_sp.strip() or raw), extracted_year


_BOILERPLATE_PATTERNS = (
    "box office", "grossed", "collected", "starring", "stars ", "playing supporting roles",
    "supporting role", "directed by", "produced by", "written by", "tentative title",
    "officially announced", "official title was announced", "released in theatres",
    "released on ", "theatrical release", "principal photography", "filming began",
    "filming ended", "shot in", "working days", "marks the ", "tamil debut",
    "telugu debut", "hindi debut", "directorial debut", "cast as", "was cast",
    "portrays a ", "described the character", "comfort zone", "experiment outside",
    "feel-good", "sync sound", "learned the language", "covid-19 lockdown",
    "music was composed", "composed the music", "soundtrack album", "soundtrack",
    "audio launch", "cinematography", "cinematographer", "edited by", "editing by",
    "special appearance", "song sequence", "released theatrically", "released during",
    "worldwide on", "rotten tomatoes", "metacritic", "critical acclaim", "mixed reviews",
    "positive reviews", "negative reviews", "cookie policy", "privacy policy",
    "subscribe to", "sign up for", "read more", "click here", "advertisement",
    "all rights reserved", "cast includes", "ensemble cast", "cast and crew",
    "find out how and where to watch", "watch ", "on netflix", "on prime video",
    "on disney+", "remake of", "remade in", "dubbed in", "budget of",
    "highest-grossing", "film festival", "nominated for", "arka media works",
    "bilingual ", "initially titled ", "main actor", "looks natural in the role",
    "delivers a fairly", "character role", "screen presence", "lives up to",
    "first half", "second half", "background score", "music director",
    "artistes' performances", "technical aspects", "free shipping", "crux of the story",
    "forms the crux", "hot summer", "gain traction", "gained traction",
    "the promotions", "teaser", "trailer", "box-office", "rating:", "verdict:",
    "debutant", "debut film", "pre-release", "hit the screens", "this friday",
    "explored many times", "telugu cinema", "hindi cinema", "tamil cinema",
    "classics like", "sets high benchmarks", "set high benchmarks", "coming to the",
    "overall,", "predictable", "screenplay", "weak writing", "poorly executed",
    "lacks depth", "emotional foundation", "short films", "inexperience",
    "audience", "manages to", "accent", "promising debut", "breezy rural",
    "preachy", "narrates it", "mem famous", "film falters", "stretched and ineffective",
    "fresh treatment", "what follows is", "familiar backdrop", "same old narrative",
    "article by", "published on:", "cast -", "did their roles", "restrained performance",
    "in the lead role", "effortless in", "predictable narration", "dragged out",
    "comedy quotient", "plus points", "minus points", "music scored by", "pleasant background",
    "emoted through", "heart-felt emotional", "cliched family", "characterisation",
    "played the role", "portrayed the role", "played a very crucial role", "produced the film",
    "under the banner", "let's figure it out", "detailed analysis", "forms the rest",
    "good script selection", "dependable lead", "girl next door", "confident performance",
    "chemistry between", "worked out well", "show stealer", "dialogue delivery",
    "comedy timing", "commendable", "generate quite a few laughs", "generating a few laughs",
    "passive role", "presence felt", "special mention", "utilised it well", "déjà vu",
    "deja vu", "more care in editing", "latter half", "capture the beauty", "production values",
    "production team", "good look and feel", "name alone evokes", "steeped in emotion",
    "releasing on", "releases on", "likable energy", "quietly powerful", "emotional scenes",
    "impresses in", "film's heart lies", "breezy entertainer", "crucial roles",
    "also read:", "comic timing", "while drawing inspiration", "surface-level scenes",
    "lights up the screen", "growing as an actor", "equally impressive", "his energy is infectious",
    "in quieter moments", "sincerity that keeps", "more experienced cast", "layer of warmth",
    "central to the story", "portrayed more convincingly", "without fresh perspective",
    "holds her own", "in her best moments",
    "after proving", "teamed up with", "reappears on screen", "after a long gap",
    "makes his debut", "makes her debut", "upcoming hero", "busy shooting",
    "spotted at", "birthday", "press meet", "audio function", "trailer launch",
    "remuneration", "fan following", "social media", "twitter", "instagram",
    "amazon prime", "aha video", "zee5", "hotstar", "jiocinema", "sony liv",
    "earlier seen in", "next project", "signed his next", "interview",
)

_PUBLISH_DATE_PREFIX_RE = re.compile(
    r"^(?:(?:updated|published)\s+(?:on\s+)?)?"
    r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}|\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))"
    r",?\s+(?:19|20)\d{2}(?:[,\s·\-|]+(?:\d{1,2}:\d{2}\s*(?:am|pm|ist|est|utc)?))?\s*[-–·|:]+\s*",
    re.IGNORECASE,
)
_INLINE_DATE_RE = re.compile(
    r"\b(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2},?\s+(?:19|20)\d{2}|\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(?:19|20)\d{2})(?:,?\s+\d{1,2}:\d{2}\s*(?:am|pm|ist|est|utc))?\b",
    re.IGNORECASE,
)


class _ParagraphHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_p = False
        self._buf: List[str] = []
        self.paragraphs: List[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"):
            self._skip_depth += 1
        elif t in ("p", "li") and self._skip_depth == 0:
            self._in_p = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"):
            self._skip_depth = max(0, self._skip_depth - 1)
        elif t in ("p", "li") and self._in_p:
            self._in_p = False
            txt = re.sub(r"\s+", " ", unescape("".join(self._buf))).strip()
            if len(txt) >= 35:
                self.paragraphs.append(txt)
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and self._in_p:
            self._buf.append(data)


def _http_get_text(url: str, timeout: float = 4.5, headers: Optional[Dict[str, str]] = None, wiki: bool = False) -> str:
    hdrs = {"User-Agent": (_WIKI_UA if wiki else _BROWSER_UA), "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _clean_story_sentences(paragraphs: List[str], max_sentences: int = 55) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    seen_toks: List[set[str]] = []
    _stop_dedup = {"the", "a", "an", "and", "or", "but", "in", "on", "at", "of", "to", "for", "with", "his", "her", "their", "film", "movie", "story"}
    for raw_p in paragraphs:
        p = re.sub(r"\[[^\]]{1,16}\]", "", str(raw_p or ""))
        p = _PUBLISH_DATE_PREFIX_RE.sub("", p).strip()
        p = re.sub(r"^(?:Story|Plot|Synopsis|Premise|Review|Film|Rating)\s*:\s*", "", p, flags=re.IGNORECASE).strip()
        p = re.sub(r"\s+", " ", p).strip()
        if not p or len(p) < 28:
            continue
        # Protect single-letter initials case-sensitively ("A. Rao") & standard honorifics
        p_safe = re.sub(r"\b([A-Z])\.\s+", r"\1<DOT> ", p)
        p_safe = re.sub(r"\b(Mr|Mrs|Ms|Dr|Sr|Jr|St|No)\.\s+", r"\1<DOT> ", p_safe, flags=re.IGNORECASE)
        raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", p_safe)
        expanded: List[str] = []
        for s in raw_sents:
            sc = s.replace("<DOT>", ".").strip()
            sc = _PUBLISH_DATE_PREFIX_RE.sub("", sc).strip()
            sc = _INLINE_DATE_RE.sub("", sc).strip(" ,;-·|")
            sc = re.sub(r"^(?:Story|Plot|Synopsis|Premise)\s*:\s*", "", sc, flags=re.IGNORECASE).strip()
            sc = re.sub(r"\s*[\u2014\u2013]\s*", ", ", sc)
            sc = sc.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
            sc = re.sub(r",\s*,+", ", ", sc)
            if sc and not sc.endswith((".", "!", "?")):
                sc += "."
            if len(sc) > 195 and "; " in sc:
                for sub in sc.split("; "):
                    sub_c = sub.strip()
                    if sub_c:
                        if not sub_c.endswith((".", "!", "?")):
                            sub_c += "."
                        expanded.append(sub_c)
            elif sc:
                expanded.append(sc)
        for s in expanded:
            sl = s.lower()
            if not (28 <= len(s) <= 230):
                continue
            if s.rstrip().endswith("?"):
                continue
            if any(ord(c) > 255 for c in s):
                continue
            if any(bp in sl for bp in _BOILERPLATE_PATTERNS):
                continue
            if s.count("http") or "@" in s:
                continue
            # Deduplicate semantically overlapping web synopsis blurbs (e.g. same auto-driver blurb across 4 articles)
            toks = {w for w in re.findall(r"[a-z]{4,}", sl) if w not in _stop_dedup}
            if toks and any((len(toks & prev) / float(max(1, len(toks | prev)))) >= 0.45 for prev in seen_toks):
                continue
            sig = re.sub(r"[^a-z0-9]+", "", sl)[:48]
            if sig and sig not in seen:
                seen.add(sig)
                if toks:
                    seen_toks.append(toks)
                out.append(s)
            if len(out) >= max_sentences:
                return out
    return out


def _extract_story_characters(sentences: List[str], movie_name: str = "") -> List[str]:
    """Extracts recurring character names solely from clean plot sentences (never places, orgs, or actor names)."""
    stop = {
        "the", "a", "an", "in", "on", "at", "after", "before", "when", "while", "during", "soon",
        "later", "meanwhile", "however", "suddenly", "although", "because", "they", "their", "then",
        "one", "two", "three", "four", "five", "six", "several", "both", "despite", "following",
        "police", "inspector", "officer", "detective", "doctor", "king", "queen", "minister",
        "hospital", "house", "village", "city", "station", "family", "friends", "india", "korea",
        "seoul", "hyderabad", "delhi", "mumbai", "london", "new", "york", "part", "film", "movie",
        "national", "security", "guard", "physical", "training", "karnataka", "andhra", "telangana",
        "tamil", "kerala", "bengaluru", "chennai", "central", "government", "state", "district",
        "court", "supreme", "high", "department", "school", "boarding", "college", "company",
        "bureau", "agency", "force", "chief", "prime", "months", "years", "later", "eventually",
        "finally", "subsequently", "complications", "recognizing", "revenge", "marriage", "wedding",
        "covid", "lockdown", "pandemic", "deepavali", "diwali", "holi", "english", "telugu",
        "hindi", "malayalam", "kannada", "dubai", "antics", "over", "across", "throughout",
        "hotel", "hotels", "ambulance", "bank", "nadu", "lucky", "john", "doe",
        "christian", "hindu", "muslim", "sheelavathi", "marijuana", "ganja",
    }
    _acronyms_skip = {"USA", "UK", "CIA", "FBI", "CBI", "NIA", "NSG", "IAS", "IPS", "IFS", "PT", "MLA", "MP", "CM", "PM", "CEO", "VIP", "TV"}
    title_low = re.sub(r"\s+", " ", (movie_name or "").strip()).lower()

    counts: Dict[str, int] = {}
    # Strip parenthesized real-life actor credits like "Sam Babu (Jagapathi Babu)" so actors stay in `cast`, not `characters`
    joined = re.sub(r"\s*\([^)]{2,40}\)", "", " ".join(sentences))
    for m in re.finditer(r"(?<![.!?]\s)\b([A-Z][a-z]{2,15}(?:\s+[A-Z][a-z]{2,15})?)\b", joined):
        cand = m.group(1).strip()
        if cand.lower() == title_low:
            continue
        parts = [p.lower() for p in cand.split()]
        if any(p in stop for p in parts):
            continue
        counts[cand] = counts.get(cand, 0) + 1
    # Also extract standalone ALL-CAPS character initials repeated in story (e.g. GVR)
    for m in re.finditer(r"\b([A-Z]{2,5})\b", joined):
        abbr = m.group(1).strip()
        if abbr not in _acronyms_skip and abbr.lower() != title_low:
            counts[abbr] = counts.get(abbr, 0) + 1
    # Also credit last/distinct single-token names repeated >=2 times inside longer titles (e.g. Prasad)
    for m in re.finditer(r"\b([A-Z][a-z]{3,14})\b", joined):
        tok = m.group(1).strip()
        if tok.lower() not in stop and tok.lower() != title_low:
            counts[tok] = counts.get(tok, 0) + (1 if tok not in counts else 0)
    ranked = [name for name, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], -len(kv[0]))) if cnt >= 2]
    if len(ranked) < 12:
        singles = [name for name, cnt in counts.items() if cnt == 1 and name not in ranked and len(name) >= 4]
        ranked.extend(singles[: max(0, 14 - len(ranked))])
    return ranked[:14]


def _extract_wiki_cast(raw_ext: str) -> List[str]:
    """Extracts clean `Actor as Role` / Cast list strictly from Wikipedia Cast section or Lead without polluting Plot."""
    cast_out: List[str] = []
    m_cast = re.search(r"==+\s*Cast\s*==+\s*(.*?)(?:\n==[^=]|\Z)", raw_ext or "", re.DOTALL | re.IGNORECASE)
    if m_cast:
        _trivia_cast_re = re.compile(r"\b(?:principal photography|released on|commenced|filming|director|produced|music|box office|soundtrack|schedule|19\d\d|20\d\d)\b", re.IGNORECASE)
        for ln in m_cast.group(1).splitlines():
            clean_ln = re.sub(r"^[\*\-\•\s]+", "", ln).strip()
            clean_ln = re.sub(r"\s*\[[^\]]+\]", "", clean_ln).strip()
            if (
                4 <= len(clean_ln) <= 95
                and "=" not in clean_ln
                and not _trivia_cast_re.search(clean_ln)
                and not clean_ln.lower().startswith(("the following", "in addition", "later", "initially"))
            ):
                cast_out.append(clean_ln)
                if len(cast_out) >= 12:
                    break
    if not cast_out and raw_ext:
        lead = raw_ext.split("\n==")[0]
        m_st = re.search(r"\b(?:stars|starring|features)\s+([^.]{10,220})\.", lead, re.IGNORECASE)
        if m_st:
            for item in re.split(r",\s*(?:and\s+)?|\band\b|\bwhile\b", m_st.group(1)):
                it = re.sub(
                    r"\b(?:in\s+the\s+lead\s+roles?|playing\s+supporting\s+roles?|play\s+supporting\s+roles?|in\s+supporting\s+roles?|in\s+pivotal\s+roles?|in\s+cameo\s+roles?)\b",
                    "",
                    item,
                    flags=re.IGNORECASE,
                ).strip(" ,.")
                if 3 <= len(it) <= 45 and not re.search(r"\b(?:film|movie|comedy|drama|thriller|released|20\d\d|19\d\d)\b", it, re.IGNORECASE):
                    cast_out.append(it)
                    if len(cast_out) >= 12:
                        break
    return cast_out


def _fetch_wikipedia_story(movie_name: str, release_year: str, industry: str) -> Dict[str, Any]:
    """Fetches Plot/Synopsis/Episodes section ONLY from English Wikipedia (with cast metadata extracted separately)."""
    clean_name, yr_hint = clean_movie_title(movie_name)
    release_year = (str(release_year or "").strip() or yr_hint)
    if not clean_name:
        return {}
    candidate_titles: List[str] = []
    # Query exact film/series title first and stop early once a confident title match appears (fast ~1.0s)
    for q in (
        f"{clean_name} {release_year} film".strip(),
        f"{clean_name} film",
        f"{clean_name} TV series",
        clean_name,
    ):
        try:
            u = "https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=5&format=json&srsearch=" + urllib.parse.quote(q)
            qobj = json.loads(_http_get_text(u, timeout=5.0, wiki=True)).get("query") or {}
            hits = qobj.get("search") or []
            if not hits:
                sugg = str((qobj.get("searchinfo") or {}).get("suggestion") or "").strip()
                if sugg:
                    u_s = "https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=5&format=json&srsearch=" + urllib.parse.quote(sugg)
                    hits = (json.loads(_http_get_text(u_s, timeout=5.0, wiki=True)).get("query") or {}).get("search") or []
            for h in hits:
                t = str(h.get("title") or "")
                if t and t not in candidate_titles:
                    candidate_titles.append(t)
            # Break early if we already found a strong title/year film or series hit
            if any(
                (clean_name.lower() in re.sub(r"\s*\([^)]*\)\s*", "", c).lower())
                and ((release_year and release_year in c) or "film" in c.lower() or "series" in c.lower())
                for c in candidate_titles
            ):
                break
        except Exception:
            pass
    if not candidate_titles:
        for oq in (f"{clean_name} {release_year}".strip(), clean_name):
            try:
                ou = "https://en.wikipedia.org/w/api.php?action=opensearch&limit=5&search=" + urllib.parse.quote(oq)
                odata = json.loads(_http_get_text(ou, timeout=4.5, wiki=True))
                if isinstance(odata, list) and len(odata) >= 2 and isinstance(odata[1], list):
                    for t in odata[1]:
                        if str(t) not in candidate_titles:
                            candidate_titles.append(str(t))
                if candidate_titles:
                    break
            except Exception:
                pass

    bad_toks = ("soundtrack", "discography", "album", "video game", "awards", "list of")
    ranked: List[Tuple[float, str]] = []
    for t in candidate_titles:
        tl = t.lower()
        if any(nf in tl for nf in bad_toks):
            continue
        t_base = re.sub(r"\s*\([^)]*\)\s*", "", t).strip().lower()
        sim = difflib.SequenceMatcher(None, clean_name.lower(), t_base).ratio()
        if clean_name.lower() in t_base or sim >= 0.60:
            bonus = 0.0
            if any(tag in tl for tag in ("film", "series", "drama", "show")):
                bonus += 0.25
            if release_year and release_year in tl:
                bonus += 0.20
            ranked.append((sim + bonus, t))
    ranked.sort(key=lambda x: x[0], reverse=True)

    for _, title in ranked[:4]:
        try:
            eu = (
                "https://en.wikipedia.org/w/api.php?action=query&prop=extracts|pageimages"
                "&pilicense=any&explaintext=1&piprop=thumbnail|original&pithumbsize=1080&format=json&titles="
                + urllib.parse.quote(title)
            )
            pages = (json.loads(_http_get_text(eu, timeout=4.0, wiki=True)).get("query") or {}).get("pages") or {}
            for p in pages.values():
                raw_ext = str(p.get("extract") or "").strip()
                if len(raw_ext) < 160:
                    continue
                # Match ONLY Plot/Premise/Synopsis/Story/Episodes and STOP strictly at the next top-level `== Heading ==`
                # so Production / Development / Casting / Release / Reception never bleed into narration!
                m_plot = re.search(
                    r"==+\s*(?:Plot|Premise|Synopsis|Storyline|Story|Episodes|Season\s+\d+)\s*==+\s*(.*?)(?:\n==[^=]|\Z)",
                    raw_ext,
                    re.DOTALL | re.IGNORECASE,
                )
                if not m_plot:
                    continue
                body = re.sub(r"==+[^=]+==+", "\n", m_plot.group(1))
                sents = _clean_story_sentences(body.splitlines(), max_sentences=55)
                if len(sents) >= 3:
                    is_tv = "series" in title.lower() or "episodes" in m_plot.group(0).lower()
                    poster_u = str((p.get("thumbnail") or {}).get("source") or (p.get("original") or {}).get("source") or "").strip()
                    cast_list = _extract_wiki_cast(raw_ext)
                    return {
                        "source": "Wikipedia",
                        "title_resolved": re.sub(r"\s*\([^)]*\)\s*", "", title).strip(),
                        "media_type": "tv_show" if is_tv else "movie",
                        "poster_url": poster_u,
                        "cast": cast_list,
                        "story_beats": sents,
                    }
        except Exception:
            pass
    return {}


def _fetch_tvmaze_story(movie_name: str, release_year: str = "", industry: str = "") -> Dict[str, Any]:
    """Fetches TV series premise + episode-by-episode storyline from TVMaze API."""
    clean_name = re.sub(r"\s+", " ", (movie_name or "").strip())
    if not clean_name:
        return {}
    # Skip TVMaze if single generic word and non-series industry/year likely refers to a feature film unless year matches
    try:
        u = "https://api.tvmaze.com/singlesearch/shows?embed=episodes&q=" + urllib.parse.quote(clean_name)
        data = json.loads(_http_get_text(u, timeout=3.5))
        show_name = str(data.get("name") or "").strip()
        if not show_name:
            return {}
        sim = difflib.SequenceMatcher(None, clean_name.lower(), show_name.lower()).ratio()
        if clean_name.lower() not in show_name.lower() and sim < 0.65:
            return {}
        prem_yr = str(data.get("premiered") or "")[:4]
        if release_year and prem_yr and abs(int(release_year) - int(prem_yr)) > 2 and sim < 0.90:
            return {}
        if release_year and prem_yr and release_year != prem_yr and len(clean_name.split()) == 1:
            return {}
        summary_html = str(data.get("summary") or "")
        summary = re.sub(r"<[^>]+>", " ", unescape(summary_html)).strip()
        paras = [summary] if summary else []
        eps = ((data.get("_embedded") or {}).get("episodes") or [])[:24]
        for ep in eps:
            ep_sum = re.sub(r"<[^>]+>", " ", unescape(str(ep.get("summary") or ""))).strip()
            if ep_sum and len(ep_sum) >= 24:
                paras.append(ep_sum)
        sents = _clean_story_sentences(paras, max_sentences=45)
        if len(sents) >= 2:
            img_d = data.get("image") or {}
            return {
                "source": "TVMaze",
                "title_resolved": show_name,
                "media_type": "tv_show",
                "poster_url": str(img_d.get("original") or img_d.get("medium") or "").strip(),
                "story_beats": sents,
            }
    except Exception:
        pass
    return {}


def _fetch_imdb_story(movie_name: str, release_year: str) -> Dict[str, Any]:
    """Fetches plot summary & synopsis from IMDb's public suggestion & plotsummary endpoints."""
    clean_name = re.sub(r"\s+", " ", (movie_name or "").strip())
    if not clean_name:
        return {}
    try:
        q = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_")
        if not q:
            return {}
        sug_url = f"https://v3.sg.media-imdb.com/suggestion/{q[0]}/{urllib.parse.quote(q[:40])}.json"
        sdata = json.loads(_http_get_text(sug_url, timeout=3.5))
        rows = [r for r in (sdata.get("d") or []) if str(r.get("id") or "").startswith("tt")]
        best_tt = None
        best_sc = -1.0
        for r in rows[:8]:
            title = str(r.get("l") or "")
            yr = str(r.get("y") or "")
            sim = difflib.SequenceMatcher(None, clean_name.lower(), title.lower()).ratio()
            sc = sim + (0.25 if (release_year and release_year == yr) else 0.0)
            if sc > best_sc and (clean_name.lower() in title.lower() or sim >= 0.58):
                best_sc = sc
                best_tt = r
        if not best_tt:
            return {}
        tt_id = best_tt["id"]
        is_tv = "series" in str(best_tt.get("qid") or "").lower()
        imdb_img = str(((best_tt.get("i") or {}).get("imageUrl") or "")).strip()
        html_txt = _http_get_text(f"https://www.imdb.com/title/{tt_id}/plotsummary/", timeout=4.0)
        parser = _ParagraphHTMLParser()
        parser.feed(html_txt)
        # Keep only story-like paragraphs (exclude short UI crumbs & spoiler disclaimers)
        plot_paras = [
            p for p in parser.paragraphs
            if len(p) >= 65 and "spoiler" not in p.lower() and "imdb" not in p.lower() and "sign in" not in p.lower()
        ]
        sents = _clean_story_sentences(plot_paras, max_sentences=45)
        if len(sents) >= 2:
            return {
                "source": "IMDb",
                "title_resolved": str(best_tt.get("l") or clean_name),
                "media_type": "tv_show" if is_tv else "movie",
                "poster_url": imdb_img,
                "story_beats": sents,
            }
        if imdb_img:
            return {
                "source": "IMDb Poster",
                "title_resolved": str(best_tt.get("l") or clean_name),
                "media_type": "tv_show" if is_tv else "movie",
                "poster_url": imdb_img,
                "story_beats": [],
            }
    except Exception:
        pass
    return {}


def _fetch_web_recap_story(movie_name: str, release_year: str, industry: str) -> Dict[str, Any]:
    """Browses movie/TV plot & recap resource websites via fast DuckDuckGo (`lite`) + direct film-site Story search."""
    clean_name, yr_hint = clean_movie_title(movie_name)
    release_year = (str(release_year or "").strip() or yr_hint)
    if not clean_name:
        return {}
    try:
        urls: List[str] = []
        snippets: List[str] = []
        preferred_hosts = tuple(
            h for vals in STORY_SOURCE_LIBRARY.values() for h in vals
        )
        # Fast fail-safe DuckDuckGo lite query + direct regional review search in parallel (never block 30s on DDG timeouts!)
        def _ddg_lite() -> None:
            try:
                from ddgs import DDGS
                q = f"{clean_name} {release_year} movie story review OR plot synopsis".strip()
                with DDGS(timeout=3.5) as ddgs:
                    items = list(ddgs.text(q, max_results=6, backend="lite") or [])
                for item in items:
                    href = str(item.get("href") or "").strip()
                    body = str(item.get("body") or "").strip()
                    if body:
                        snippets.append(body)
                    if href.startswith("http") and "youtube.com" not in href and href not in urls:
                        urls.append(href)
            except Exception:
                pass

        def _direct_gulte() -> None:
            try:
                slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-")
                s_html = _http_get_text("https://www.gulte.com/?s=" + urllib.parse.quote(clean_name), timeout=3.5)
                for h_u in re.findall(r'https?://www\.gulte\.com/moviereviews/\d+/[^\s"\'<>]+', s_html, re.I):
                    if slug.split("-")[0] in h_u.lower() and h_u not in urls:
                        urls.append(h_u)
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=2) as sub_p:
            f1 = sub_p.submit(_ddg_lite)
            f2 = sub_p.submit(_direct_gulte)
            for f in (f1, f2):
                try:
                    f.result(timeout=4.5)
                except Exception:
                    pass

        urls.sort(key=lambda u: 0 if any(h in u.lower() for h in preferred_hosts) else 1)

        collected_paras: List[str] = []
        sources_hit: List[str] = []
        for u in urls[:4]:
            try:
                if "wikipedia.org" in u.lower():
                    continue
                html_txt = _http_get_text(u, timeout=3.5)
                parser = _ParagraphHTMLParser()
                parser.feed(html_txt)
                good_p = [
                    p for p in parser.paragraphs
                    if len(p) >= 60 and sum(1 for c in p if ord(c) < 256) >= len(p) * 0.90
                    and clean_name.split()[0].lower() in (html_txt[:8000].lower())
                    and not any(bp in p.lower() for bp in ("rating:", "artistes'", "performances:", "verdict:", "cast:", "article by", "published on:"))
                ]
                # Prefer paragraphs starting at explicit Story:/Plot: marker when reviewing entertainment articles
                story_idx = next((idx for idx, p in enumerate(good_p) if re.match(r"^(?:Story|Plot|Synopsis|The story)\b", p.strip(), re.IGNORECASE)), None)
                if story_idx is not None:
                    # Keep up to the performance/review breakdown section (max 6 story paragraphs)
                    slice_p: List[str] = []
                    for p in good_p[story_idx:story_idx + 6]:
                        if re.match(r"^(?:Artistes|Performances|Analysis|Highlights|Technical|Plus Points|Minus Points|Verdict)\s*:", p.strip(), re.IGNORECASE):
                            break
                        slice_p.append(p)
                    good_p = slice_p
                if len(good_p) >= 1:
                    collected_paras.extend(good_p[:8])
                    host = urllib.parse.urlparse(u).netloc.replace("www.", "")
                    if host and host not in sources_hit:
                        sources_hit.append(host)
            except Exception:
                continue
        using_snippets_only = False
        if not collected_paras and snippets:
            collected_paras = snippets
            sources_hit.append("Web Synopsis")
            using_snippets_only = True
        sents = _clean_story_sentences(collected_paras, max_sentences=(3 if using_snippets_only else 35))
        if sents:
            return {
                "source": ", ".join(sources_hit) or "Film Web",
                "title_resolved": clean_name,
                "media_type": "movie",
                "story_beats": sents,
            }
    except Exception:
        pass
    return {}


def _fetch_itunes_story(movie_name: str) -> Dict[str, Any]:
    clean_name = re.sub(r"\s+", " ", (movie_name or "").strip())
    if not clean_name:
        return {}
    try:
        itu = "https://itunes.apple.com/search?entity=movie&limit=5&term=" + urllib.parse.quote(clean_name)
        res_it = json.loads(_http_get_text(itu, timeout=3.5)).get("results") or []
        for row in res_it:
            tn = str(row.get("trackName") or "")
            desc = re.sub(r"\s+", " ", str(row.get("longDescription") or "")).strip()
            if len(desc) >= 85 and (clean_name.lower() in tn.lower() or difflib.SequenceMatcher(None, clean_name.lower(), tn.lower()).ratio() >= 0.65):
                sents = _clean_story_sentences([desc], max_sentences=12)
                if sents:
                    art = str(row.get("artworkUrl100") or "").replace("100x100bb", "1000x1000bb")
                    return {
                        "source": "Apple Film Catalog",
                        "title_resolved": tn,
                        "media_type": "movie",
                        "genre_tone": str(row.get("primaryGenreName") or ""),
                        "poster_url": art,
                        "story_beats": sents,
                    }
    except Exception:
        pass
    return {}


def _fetch_regional_wiki_story(movie_name: str, release_year: str = "", industry: str = "") -> Dict[str, Any]:
    """Queries regional Indian Wikipedia wikis (`te`, `hi`, `ta`) for Plot sections when English Wikipedia lacks full coverage."""
    clean_name, yr_hint = clean_movie_title(movie_name)
    release_year = (str(release_year or "").strip() or yr_hint)
    if not clean_name:
        return {}
    wiki_hosts = ["te.wikipedia.org", "hi.wikipedia.org", "ta.wikipedia.org"]
    for wh in wiki_hosts:
        try:
            su = f"https://{wh}/w/api.php?action=query&list=search&srlimit=3&format=json&srsearch=" + urllib.parse.quote(f"{clean_name} {release_year}".strip())
            hits = ((json.loads(_http_get_text(su, timeout=3.0, wiki=True)).get("query") or {}).get("search") or [])
            for h in hits[:2]:
                title = str(h.get("title") or "").strip()
                if not title:
                    continue
                eu = f"https://{wh}/w/api.php?action=query&prop=extracts&explaintext=1&format=json&titles=" + urllib.parse.quote(title)
                pages = ((json.loads(_http_get_text(eu, timeout=3.5, wiki=True)).get("query") or {}).get("pages") or {})
                for p in pages.values():
                    raw_ext = str(p.get("extract") or "").strip()
                    m_plot = re.search(
                        r"==+\s*(?:కథ|కథాంశం|కథనం|कहानी|कथानक|கதை|Plot|Synopsis)\s*==+\s*(.*?)(?:\n==[^=]|\Z)",
                        raw_ext,
                        re.DOTALL | re.IGNORECASE,
                    )
                    if m_plot:
                        body = re.sub(r"==+[^=]+==+", "\n", m_plot.group(1))
                        lines = [ln.strip() for ln in body.splitlines() if len(ln.strip()) >= 28]
                        if len(lines) >= 2:
                            return {
                                "source": wh,
                                "title_resolved": title,
                                "media_type": "movie",
                                "story_beats": lines[:18],
                            }
        except Exception:
            continue
    return {}


def browse_story_knowledge(
    movie_name: str,
    release_year: str = "",
    industry: str = "",
    max_wall_sec: float = 13.0,
) -> Dict[str, Any]:
    """
    Concurrently queries Wikipedia, IMDb, TVMaze, curated recap sites (`ddgs`), and iTunes
    to build a verified chronological story outline + character names for any movie or TV show.
    """
    clean_name, yr_hint = clean_movie_title(movie_name)
    release_year = (str(release_year or "").strip() or yr_hint)
    if not clean_name or clean_name.lower() in ("movie", "test", "video", "clip", "sample"):
        return {
            "found": False,
            "title_resolved": clean_name or "Movie",
            "media_type": "movie",
            "sources_used": [],
            "characters": [],
            "cast": [],
            "cast_summary": "",
            "story_beats": [],
            "opening_premise": "",
            "full_story_arc": "",
        }

    cache_k = f"{clean_name}|{release_year}|{industry}".lower()
    if cache_k in _STORY_CACHE:
        return dict(_STORY_CACHE[cache_k])

    results: List[Dict[str, Any]] = []
    pool = ThreadPoolExecutor(max_workers=6)
    futs = [
        pool.submit(_fetch_wikipedia_story, clean_name, str(release_year or "").strip(), str(industry or "").strip()),
        pool.submit(_fetch_regional_wiki_story, clean_name, str(release_year or "").strip(), str(industry or "").strip()),
        pool.submit(_fetch_imdb_story, clean_name, str(release_year or "").strip()),
        pool.submit(_fetch_tvmaze_story, clean_name, str(release_year or "").strip(), str(industry or "").strip()),
        pool.submit(_fetch_web_recap_story, clean_name, str(release_year or "").strip(), str(industry or "").strip()),
        pool.submit(_fetch_itunes_story, clean_name),
    ]
    poster_only_urls: List[str] = []
    try:
        for fut in as_completed(futs, timeout=max_wall_sec):
            try:
                res = fut.result(timeout=0.5)
                if res:
                    if res.get("story_beats"):
                        results.append(res)
                    elif res.get("poster_url"):
                        poster_only_urls.append(str(res["poster_url"]))
            except Exception:
                continue
    except Exception:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if not results:
        out_empty = {
            "found": False,
            "title_resolved": clean_name,
            "media_type": "movie",
            "sources_used": [],
            "characters": [],
            "story_beats": [],
            "opening_premise": "",
            "full_story_arc": "",
        }
        _STORY_CACHE[cache_k] = out_empty
        return dict(out_empty)

    # Prefer detailed chronological sources (Wikipedia > IMDb > TVMaze > Film Web > Apple)
    prio = {"Wikipedia": 0, "IMDb": 1, "TVMaze": 2, "Apple Film Catalog": 4}
    results.sort(key=lambda r: (prio.get(r.get("source", ""), 3), -len(r.get("story_beats") or [])))
    primary = results[0]

    merged_beats: List[str] = list(primary.get("story_beats") or [])
    seen_sigs = {re.sub(r"[^a-z0-9]+", "", s.lower())[:40] for s in merged_beats}
    # Preserve pure chronological order when primary source already provides rich coverage (>= 14 beats),
    # or merge genuinely distinct complementary plot developments cleanly when > 12s/long recap needs more beats
    if len(merged_beats) < 14:
        for extra in results[1:]:
            if len(merged_beats) >= 55:
                break
            for s in (extra.get("story_beats") or []):
                sig = re.sub(r"[^a-z0-9]+", "", s.lower())[:40]
                s_toks = {w for w in re.findall(r"[a-z]{4,}", s.lower()) if w not in {"that", "this", "with", "from", "into", "their", "then"}}
                overlaps = any(
                    (len(s_toks & {w for w in re.findall(r"[a-z]{4,}", m_b.lower()) if w not in {"that", "this", "with", "from", "into", "their", "then"}}) / float(max(1, len(s_toks)))) >= 0.45
                    for m_b in merged_beats
                ) if s_toks else False
                if sig and sig not in seen_sigs and not overlaps and len(merged_beats) < 55:
                    seen_sigs.add(sig)
                    merged_beats.append(s)

    sources_used = []
    for r in results:
        src = str(r.get("source") or "").strip()
        if src and src not in sources_used:
            sources_used.append(src)

    cast_list: List[str] = []
    for r in results:
        for c_item in (r.get("cast") or []):
            if c_item and c_item not in cast_list:
                cast_list.append(str(c_item))
    cast_summary = "; ".join(cast_list[:10])
    chars = _extract_story_characters(merged_beats, clean_name)
    opening_premise = " ".join(merged_beats[:2])[:320]
    full_arc = " ".join(merged_beats[:28])[:3600]
    poster_url = ""
    # Prefer HD posters (IMDb / Apple / TVMaze > Wikipedia thumbnail)
    all_posters = [str(r.get("poster_url") or "").strip() for r in results if str(r.get("poster_url") or "").strip().startswith("http")] + poster_only_urls
    all_posters.sort(key=lambda u: 1 if "upload.wikimedia.org" in u.lower() else 0)
    if all_posters:
        poster_url = all_posters[0]
    out = {
        "found": True,
        "title_resolved": str(primary.get("title_resolved") or clean_name),
        "media_type": str(primary.get("media_type") or "movie"),
        "sources_used": sources_used,
        "characters": chars,
        "cast": cast_list[:12],
        "cast_summary": cast_summary,
        "story_beats": merged_beats,
        "opening_premise": opening_premise,
        "full_story_arc": full_arc,
        "poster_url": poster_url,
    }
    _STORY_CACHE[cache_k] = out
    logger.info(
        "StoryBrowser resolved '%s' -> '%s' (%s, %d beats via %s)",
        clean_name, out["title_resolved"], out["media_type"], len(merged_beats), ", ".join(sources_used),
    )
    return dict(out)


def _scoped_story_pool(
    story_info: Dict[str, Any],
    part: int = 1,
    num_parts: int = 2,
) -> List[str]:
    beats = list(story_info.get("story_beats") or [])
    if not beats:
        return []
    n = len(beats)
    if part == 1 and num_parts >= 2 and n >= 6:
        max_idx = max(3, int(round(n * 0.70)))
        # Complete an unresolved subplot/flashback reveal cleanly instead of chopping mid-arc
        max_cap = min(n - 2, max(max_idx, int(round(n * 0.83))))
        while max_idx < max_cap:
            nxt_l = (beats[max_idx] or "").strip().lower()
            prev_l = (beats[max_idx - 1] or "").strip().lower()
            if nxt_l.startswith(("however", "pandey", "after being", "meanwhile", "when ", "despite")) or any(
                k in prev_l for k in ("attempt to kill", "plots his", "escape", "accused", "imprisoned")
            ):
                max_idx += 1
            else:
                break
        raw_pool = beats[:max_idx]
    elif part >= 2 and num_parts >= 2 and n >= 6:
        start_idx = max(0, int(round(n * 0.50)))
        raw_pool = beats[start_idx:]
    else:
        raw_pool = beats

    # Deduplicate overlapping plot turns merged from multiple sources (Wikipedia + IMDb + Web)
    stop_w = {"the", "a", "an", "and", "or", "but", "to", "in", "on", "of", "for", "with", "his", "her", "their", "then", "that", "this", "from", "into"}
    deduped: List[str] = []
    seen_sets: List[set[str]] = []
    for s in raw_pool:
        toks = {w for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in stop_w}
        if not toks:
            continue
        is_dup = False
        for prev in seen_sets:
            if (len(toks & prev) / float(max(1, len(toks | prev)))) >= 0.48:
                is_dup = True
                break
        if not is_dup:
            deduped.append(s)
            seen_sets.append(toks)
    return deduped


def allocate_story_slices_for_chapters(
    story_info: Dict[str, Any],
    num_chapters: int,
    part: int = 1,
    num_parts: int = 2,
) -> List[Dict[str, str]]:
    """
    Distributes unique, non-overlapping chronological plot beats 1-to-1 across `num_chapters`.
    Each plot sentence is assigned to AT MOST ONE chapter (never duplicated across adjacent
    chapters); any extra intermediate scenes carry empty `plot` + a concise `bridge` hint so
    the AI narrates the actual movie footage connecting those story milestones.
    """
    pool = _scoped_story_pool(story_info, part=part, num_parts=num_parts)
    n_ch = max(1, int(num_chapters))
    if not pool:
        return [{"plot": "", "bridge": ""} for _ in range(n_ch)]

    # Expand long multi-event sentences whenever we need more beats for 4m/10m recaps
    expanded: List[str] = []
    _split_re = re.compile(
        r"(?:;\s+|,\s+(?:and\s+(?=(?:he|she|they|it|his|her|[A-Z][a-z]+)\b)|but\s+(?=(?:he|she|they|[A-Z][a-z]+)\b)|while\s+(?=(?:he|she|they|[A-Z][a-z]+)\b)|after\s+(?=(?:he|she|they|[A-Z][a-z]+)\b)|where\s+(?=(?:he|she|they|[A-Z][a-z]+)\b))|\s+(?=where\s+(?:he|she|they)\b))",
        re.IGNORECASE,
    )
    _weak_starts = ("later ", "eventually ", "soon ", "then ", "the media ", "this incident ")
    for s in pool:
        if len(pool) < n_ch and len(s) > 78:
            parts = _split_re.split(s)
            good_parts = []
            valid_split = len(parts) >= 2
            for raw_p in parts:
                p = re.sub(r"^(?:and|but|while|where|which)\s+", "", raw_p.strip().lstrip(",; ")).strip().rstrip(",; ")
                p_low = p.lower()
                if len(p.split()) < 6 or any(p_low.startswith(ws) for ws in _weak_starts):
                    valid_split = False
                    break
                if p[0].islower():
                    p = p[0].upper() + p[1:]
                if not p.endswith((".", "!", "?")):
                    p += "."
                good_parts.append(p)
            if valid_split and len(good_parts) >= 2:
                expanded.extend(good_parts)
                continue
        expanded.append(s)

    m = len(expanded)
    out = [{"plot": "", "bridge": ""} for _ in range(n_ch)]

    if m >= n_ch:
        # Pick n_ch strictly increasing indices from expanded without repeating any index
        prev_idx = -1
        for i in range(n_ch):
            ideal = int(round(i * (m - 1) / float(max(1, n_ch - 1))))
            idx = max(prev_idx + 1, min(m - (n_ch - i), ideal))
            out[i]["plot"] = expanded[idx]
            prev_idx = idx
    else:
        # Spread m unique beats evenly across n_ch slots; intermediate slots stay unspoiled
        # (never previewing the upcoming beat as 'Next turn:' so scenes never duplicate).
        prev_slot = -1
        for j in range(m):
            ideal_slot = int(round(j * (n_ch - 1) / float(max(1, m - 1))))
            slot = max(prev_slot + 1, min(n_ch - (m - j), ideal_slot))
            out[slot]["plot"] = expanded[j]
            prev_slot = slot
    return out


def get_story_slice_for_fraction(
    story_info: Dict[str, Any],
    frac: float,
    part: int = 1,
    num_parts: int = 2,
) -> str:
    """
    Maps normalized video timeline fraction `[0.0 .. 1.0]` cleanly onto a single chronological sentence.
    """
    pool = _scoped_story_pool(story_info, part=part, num_parts=num_parts)
    if not pool:
        return ""
    center = max(0, min(len(pool) - 1, int(round(max(0.0, min(1.0, frac)) * (len(pool) - 1)))))
    return pool[center][:320]


def download_title_poster(poster_url: str, dest_path: str) -> Optional[str]:
    """Downloads verified movie/TV title poster image locally when no embedded title card exists in clip."""
    url = str(poster_url or "").strip()
    if not url.startswith(("http://", "https://")):
        return None
    try:
        is_wiki = "wikipedia.org" in url.lower() or "wikimedia.org" in url.lower()
        hdrs = {"User-Agent": (_WIKI_UA if is_wiki else _BROWSER_UA)}
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            blob = resp.read()
        if not blob or len(blob) < 4096:
            return None
        import os as _os
        from PIL import Image as _PILImage
        import io as _io
        img = _PILImage.open(_io.BytesIO(blob)).convert("RGB")
        if min(img.size) < 160:
            return None
        _os.makedirs(_os.path.dirname(_os.path.abspath(dest_path)), exist_ok=True)
        img.save(dest_path, format="JPEG", quality=92)
        return dest_path if _os.path.isfile(dest_path) else None
    except Exception:
        return None
