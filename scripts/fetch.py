"""Thu thập RSS/Atom song song, có timeout, thử lại, tôn trọng robots.txt."""
from __future__ import annotations

import calendar
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib import robotparser
from urllib.parse import urlsplit

import feedparser
import requests

from .utils import clean_text, log, now_utc, word_count


@dataclass
class Item:
    nguon: str
    quoc_gia: str
    ngon_ngu: str
    loai_nguon: str
    uu_tien: int
    the_loai_goc: str
    loai_bai_mac_dinh: str
    feed_url: str
    tieu_de_goc: str
    link: str
    mo_ta: str
    toan_van: str
    thoi_gian_goc: datetime
    the_feed: list[str] = field(default_factory=list)

    @property
    def noi_dung_goc(self) -> str:
        """Phần nội dung được phép dùng: toàn văn (nếu điều khoản cho phép) hoặc mô tả."""
        return self.toan_van or self.mo_ta

    @property
    def chi_co_mo_ta(self) -> bool:
        return not self.toan_van

    @property
    def so_tu_goc(self) -> int:
        return word_count(self.noi_dung_goc)


@dataclass
class FeedResult:
    src: dict
    ok: bool
    items: list[Item]
    error: str = ""
    seconds: float = 0.0
    total_entries: int = 0
    newest: str = ""
    has_full_content: bool = False


class Robots:
    def __init__(self, ua: str, timeout: int):
        self.ua = ua
        self.timeout = timeout
        self.cache: dict[str, robotparser.RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self.cache:
            rp = robotparser.RobotFileParser()
            try:
                r = requests.get(base + "/robots.txt", headers={"User-Agent": self.ua}, timeout=self.timeout)
                if r.status_code >= 400:
                    rp = None  # không có robots.txt -> được phép
                else:
                    rp.parse(r.text.splitlines())
            except requests.RequestException:
                rp = None
            self.cache[base] = rp
        rp = self.cache[base]
        return True if rp is None else rp.can_fetch(self.ua, url)


def _entry_time(e) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(key)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return None


def _fetch_one(src: dict, cfg: dict, robots: Robots, since: datetime) -> FeedResult:
    t0 = time.monotonic()
    ua = cfg["user_agent"]
    tcfg = cfg["thu_thap"]
    url = src["url"]
    try:
        if tcfg.get("ton_trong_robots_txt", True) and not robots.allowed(url):
            return FeedResult(src, False, [], "robots.txt không cho phép", time.monotonic() - t0)
        last_err = ""
        resp = None
        for attempt in range(1 + int(tcfg.get("so_lan_thu_lai", 1))):
            try:
                resp = requests.get(
                    url,
                    headers={"User-Agent": ua, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
                    timeout=tcfg.get("timeout_giay", 15),
                )
                if resp.status_code == 200:
                    break
                last_err = f"HTTP {resp.status_code}"
                if resp.status_code in (401, 403, 404, 410, 451):
                    break  # không thử lại, không lách chặn
            except requests.RequestException as ex:
                last_err = type(ex).__name__
            time.sleep(1.5)
        if resp is None or resp.status_code != 200:
            return FeedResult(src, False, [], last_err or "lỗi tải", time.monotonic() - t0)

        parsed = feedparser.parse(resp.content)
        if parsed.bozo and not parsed.entries:
            return FeedResult(src, False, [], f"không đọc được feed ({type(parsed.bozo_exception).__name__})", time.monotonic() - t0)

        items: list[Item] = []
        newest = None
        has_full = False
        for e in parsed.entries:
            link = (e.get("link") or "").strip()
            title = clean_text(e.get("title"))
            if not link or not title:
                continue
            ts = _entry_time(e)
            if ts is None:
                ts = now_utc()  # feed không ghi giờ: coi như mới thấy
            if newest is None or ts > newest:
                newest = ts
            if ts < since or ts > now_utc() + timedelta(hours=2):
                continue
            desc = clean_text(e.get("summary") or e.get("description"))
            full = ""
            contents = e.get("content") or []
            if contents:
                full_candidate = clean_text(" \n".join(c.get("value", "") for c in contents))
                if word_count(full_candidate) > word_count(desc) + 80:
                    has_full = True
                    if src.get("toan_van"):
                        full = full_candidate
            if desc.strip().lower() == title.strip().lower():
                desc = ""
            tags = [clean_text(t.get("term", "")) for t in (e.get("tags") or [])][:5]
            items.append(Item(
                nguon=src["ten"], quoc_gia=src["quoc_gia"], ngon_ngu=src.get("ngon_ngu", "en"),
                loai_nguon=src.get("loai_nguon", "tu_nhan"), uu_tien=int(src.get("uu_tien", 2)),
                the_loai_goc=src.get("the_loai_goc", "Thời sự – Chính trị"),
                loai_bai_mac_dinh=src.get("loai_bai_mac_dinh", "Tin"),
                feed_url=url, tieu_de_goc=title, link=link, mo_ta=desc, toan_van=full,
                thoi_gian_goc=ts, the_feed=[t for t in tags if t],
            ))
        return FeedResult(src, True, items, "", time.monotonic() - t0, len(parsed.entries),
                          newest.strftime("%Y-%m-%dT%H:%MZ") if newest else "", has_full)
    except Exception as ex:  # một nguồn lỗi không được làm hỏng cả lượt chạy
        return FeedResult(src, False, [], f"{type(ex).__name__}: {ex}"[:200], time.monotonic() - t0)


def fetch_all(sources: list[dict], cfg: dict, include_disabled: bool = False) -> list[FeedResult]:
    tcfg = cfg["thu_thap"]
    since = now_utc() - timedelta(hours=tcfg.get("chi_lay_bai_trong_gio", 48))
    robots = Robots(cfg["user_agent"], tcfg.get("timeout_giay", 15))
    active = [s for s in sources if include_disabled or s.get("bat", True)]
    with ThreadPoolExecutor(max_workers=tcfg.get("so_luong_song_song", 16)) as ex:
        results = list(ex.map(lambda s: _fetch_one(s, cfg, robots, since), active))
    for r in results:
        if r.ok:
            log.info("Nguồn OK  %-28s %3d bài (%.1fs)", f"{r.src['ten']} [{r.src['quoc_gia']}]", len(r.items), r.seconds)
        else:
            log.warning("Nguồn LỖI %-28s %s", f"{r.src['ten']} [{r.src['quoc_gia']}]", r.error)
    return results
