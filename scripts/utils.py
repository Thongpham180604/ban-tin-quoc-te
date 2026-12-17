"""Hàm dùng chung: đọc cấu hình, chuẩn hóa văn bản, URL, thời gian, ghi JSON."""
from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BANTIN_DATA") or ROOT / "data")

log = logging.getLogger("bantin")


def setup_logging() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def load_yaml(name: str) -> dict:
    with open(ROOT / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config() -> dict:
    return load_yaml("config.yaml")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- văn bản

def unaccent(s: str) -> str:
    """Bỏ dấu tiếng Việt (và dấu Latin nói chung), chữ thường."""
    s = s.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", s).lower()


def slugify(s: str) -> str:
    s = unaccent(s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style|iframe|object|embed|noscript)[^>]*>.*?</\1>", re.S | re.I)
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(raw: str | None) -> str:
    """Biến HTML thành văn bản thuần, đã làm sạch (chống chèn mã).

    Web chỉ hiển thị văn bản qua textContent nên không có HTML nào được thực thi;
    hàm này còn bỏ thẻ script/style và ký tự điều khiển.
    """
    if not raw:
        return ""
    s = _SCRIPT_RE.sub(" ", raw)
    s = re.sub(r"<\s*(br|/p|/div|/li|/h\d)\s*/?>", "\n", s, flags=re.I)
    s = _TAG_RE.sub(" ", s)
    s = html.unescape(s)
    s = _CTRL_RE.sub("", s)
    s = s.replace("\u00a0", " ")
    lines = [_WS_RE.sub(" ", ln).strip() for ln in s.split("\n")]
    out = "\n".join(ln for ln in lines if ln)
    return out.strip()


def word_count(s: str) -> int:
    # Tiếng Nhật/Trung không có khoảng trắng: quy đổi ~2 ký tự = 1 từ
    cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", s))
    words = len(re.findall(r"[^\s\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+", s))
    return words + cjk // 2


# ---------------------------------------------------------------- URL

_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|cmpid|ocid|at_|ito|xtor|rss|cid$|ref$|src$)", re.I)


def normalize_url(url: str) -> str:
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not _TRACKING.match(k)]
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(sorted(q)), ""))


def short_hash(s: str, n: int = 12) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


def title_key(title: str) -> str:
    t = re.sub(r"[^\w]+", " ", unaccent(title)).strip()
    return short_hash(t, 16)


# ---------------------------------------------------------------- JSON

def read_json(path: Path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        log.warning("File JSON hỏng, bỏ qua: %s", path)
        return default


def write_json(path: Path, obj, compact: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
