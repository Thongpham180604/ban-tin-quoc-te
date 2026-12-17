"""Kho dữ liệu: trạng thái chống trùng, gộp sự kiện, ghi các file JSON cho web."""
from __future__ import annotations

import re
import shutil
from collections import defaultdict
from datetime import datetime, timedelta

from .utils import DATA, iso, log, now_utc, parse_iso, read_json, slugify, unaccent, write_json

CARD_KEYS = ["id", "nguon", "quocGia", "thoiGianGoc", "thoiGianCapNhat", "tieuDe", "sapo", "theLoai", "the",
             "loaiBai", "nhanNguon", "suKienId", "canKiemTra", "cheDo", "chiMoTa", "p"]


def card_of(article: dict) -> dict:
    return {k: article.get(k) for k in CARD_KEYS}


def day_path(dt: datetime) -> str:
    return dt.strftime("%Y/%m/%d")


# ---------------------------------------------------------------- trạng thái

class State:
    """data/state.json: bài đã thấy (chống trùng) và từ khóa sự kiện. Không đưa lên web."""

    def __init__(self):
        self.path = DATA / "state.json"
        raw = read_json(self.path, {})
        self.seen: dict[str, dict] = raw.get("seen", {})
        self.events: dict[str, dict] = raw.get("events", {})
        self.fail_streak: int = raw.get("fail_streak", 0)

    def lookup(self, keys: list[str]) -> dict | None:
        for k in keys:
            if k in self.seen:
                return self.seen[k]
        return None

    def mark(self, keys: list[str], mode: str, art_id: str, when: str) -> None:
        for k in keys:
            self.seen[k] = {"m": mode, "id": art_id, "t": when}

    def prune(self, days: int = 7) -> None:
        cutoff = iso(now_utc() - timedelta(days=days))
        self.seen = {k: v for k, v in self.seen.items() if v.get("t", "") >= cutoff}
        cutoff_ev = iso(now_utc() - timedelta(hours=72))
        self.events = {k: v for k, v in self.events.items() if v.get("t", "") >= cutoff_ev}

    def save(self) -> None:
        write_json(self.path, {"seen": self.seen, "events": self.events, "fail_streak": self.fail_streak})


# ---------------------------------------------------------------- gộp sự kiện

_STOP = {"the", "a", "an", "of", "in", "on", "for", "to", "and", "with", "after", "over", "new", "says", "say",
         "amid", "at", "by", "as", "is", "be", "from", "news", "report", "us", "vs"}


def event_tokens(article: dict) -> set[str]:
    toks: set[str] = set()
    for kw in article.get("tuKhoaSuKien") or []:
        for w in re.findall(r"[a-z0-9]+", unaccent(kw)):
            if w not in _STOP and len(w) > 1:
                toks.add(w)
    for p in article.get("doiChieuTen") or []:
        name = unaccent(p.get("goc") or "")
        if re.fullmatch(r"[a-z0-9 .'\-]+", name or "-"):
            for w in re.findall(r"[a-z0-9]+", name):
                if w not in _STOP and len(w) > 2:
                    toks.add(w)
    return toks


def assign_event(article: dict, state: State, threshold: float = 0.34, min_shared: int = 3) -> str:
    """Gán suKienId: id của bài sớm nhất trong nhóm có từ khóa tương đồng."""
    mine = event_tokens(article)
    best, best_sim = None, 0.0
    if len(mine) >= min_shared:
        for other_id, ev in state.events.items():
            other = set(ev["k"])
            shared = len(mine & other)
            if shared < min_shared:
                continue
            sim = shared / len(mine | other)
            if sim > best_sim:
                best, best_sim = ev, sim
    ev_id = best["e"] if best and best_sim >= threshold else article["id"]
    state.events[article["id"]] = {"k": sorted(mine), "e": ev_id, "t": article["thoiGianCapNhat"]}
    return ev_id


# ---------------------------------------------------------------- ghi file

def save_articles(articles: list[dict], cfg: dict) -> set[str]:
    """Ghi bài chi tiết và thêm thẻ vào file ngày. Trả về các ngày bị thay đổi (YYYY/MM/DD)."""
    by_day: dict[str, list[dict]] = defaultdict(list)
    for a in articles:
        write_json(DATA / "bai" / a["p"] / f"{a['id']}.json", a)
        by_day[a["p"]].append(card_of(a))
    for day, cards in by_day.items():
        path = DATA / f"{day}.json"
        existing = read_json(path, [])
        ids = {c["id"] for c in cards}
        merged = [c for c in existing if c["id"] not in ids] + cards
        merged.sort(key=lambda c: c["thoiGianGoc"], reverse=True)
        write_json(path, merged)
    return set(by_day)


def load_days(days: int) -> list[dict]:
    out: list[dict] = []
    today = now_utc()
    for i in range(days + 1):
        d = today - timedelta(days=i)
        out += read_json(DATA / f"{day_path(d)}.json", [])
    return out


def refresh_event_ids(cards: list[dict], state: State) -> None:
    for c in cards:
        ev = state.events.get(c["id"])
        if ev:
            c["suKienId"] = ev["e"]


def build_indexes(cfg: dict, state: State, changed_days: set[str]) -> None:
    now = now_utc()
    recent = load_days(30)
    refresh_event_ids(recent, state)
    recent.sort(key=lambda c: c["thoiGianGoc"], reverse=True)

    cutoff48 = iso(now - timedelta(hours=48))
    latest = [c for c in recent if c["thoiGianGoc"] >= cutoff48]
    write_json(DATA / "latest.json", {"capNhat": iso(now), "bai": latest})

    n = int(cfg["luu_tru"].get("so_bai_moi_file_index", 300))
    idx_dir = DATA / "index"
    by_key: dict[str, list[dict]] = defaultdict(list)
    for c in recent:
        by_key[slugify(c["theLoai"] or "khac")].append(c)
        by_key[(c["quocGia"] or "xx").lower()].append(c)
    keys = {t["ma"] for t in cfg["the_loai"]} | {q.lower() for q in cfg["quoc_gia"]}
    for key in keys | set(by_key):
        write_json(idx_dir / f"{key}.json", {"capNhat": iso(now), "bai": by_key.get(key, [])[:n]})

    # chỉ mục tìm kiếm theo tháng (chỉ dựng lại tháng có thay đổi)
    months = {d[:7] for d in changed_days} | {now.strftime("%Y/%m")}
    for ym in months:
        y, m = ym.split("/")
        month_cards: list[dict] = []
        for f in sorted((DATA / y / m).glob("*.json")) if (DATA / y / m).exists() else []:
            month_cards += read_json(f, [])
        entries = []
        for c in month_cards:
            art = read_json(DATA / "bai" / c["p"] / f"{c['id']}.json", None)
            extra = []
            if art:
                extra = (art.get("nhanVat") or []) + (art.get("diaDanh") or [])
            blob = " ".join([c.get("tieuDe") or "", c.get("sapo") or "", " ".join(c.get("the") or []), " ".join(extra)])
            entries.append({"id": c["id"], "p": c["p"], "t": c["tieuDe"], "d": c["thoiGianGoc"],
                            "qg": c["quocGia"], "tl": c["theLoai"], "n": c["nguon"],
                            "k": re.sub(r"\s+", " ", unaccent(blob)).strip()})
        write_json(DATA / f"search-{y}-{m}.json", entries)

    # danh mục file có sẵn, để web không gọi file không tồn tại
    day_files = sorted(str(f.relative_to(DATA).with_suffix("")) for f in DATA.glob("[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9].json"))
    months_av = sorted(f.stem.replace("search-", "") for f in DATA.glob("search-*.json"))
    write_json(DATA / "manifest.json", {"capNhat": iso(now), "ngay": day_files, "timKiem": months_av})


def cleanup(cfg: dict) -> int:
    """Xóa bài chi tiết cũ hơn N ngày (thẻ tiêu đề + sapo trong file ngày vẫn giữ)."""
    keep = int(cfg["luu_tru"].get("so_ngay_giu_chi_tiet", 90))
    cutoff = (now_utc() - timedelta(days=keep)).strftime("%Y/%m/%d")
    removed = 0
    base = DATA / "bai"
    if not base.exists():
        return 0
    for ydir in sorted(base.iterdir()):
        for mdir in sorted(ydir.iterdir()) if ydir.is_dir() else []:
            for ddir in sorted(mdir.iterdir()) if mdir.is_dir() else []:
                key = f"{ydir.name}/{mdir.name}/{ddir.name}"
                if key < cutoff:
                    removed += len(list(ddir.glob("*.json")))
                    shutil.rmtree(ddir)
            if mdir.is_dir() and not any(mdir.iterdir()):
                mdir.rmdir()
        if ydir.is_dir() and not any(ydir.iterdir()):
            ydir.rmdir()
    if removed:
        log.info("Dọn dẹp: xóa %d bài chi tiết cũ hơn %d ngày", removed, keep)
    return removed


def parse_time(s: str) -> datetime:
    return parse_iso(s)
