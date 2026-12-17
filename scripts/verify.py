"""Kiểm tra chất lượng bản tóm lược.

- Mọi con số trong bản tiếng Việt phải có trong bài gốc (tính quy đổi định dạng
  số kiểu Việt/Anh và các đơn vị nghìn/triệu/tỷ, million/billion, 万/億...).
- Tên riêng dạng Latin trong bản tiếng Việt, và các cặp đối chiếu tên AI trả về,
  phải xuất hiện trong bài gốc.
- Không sót tiếng nước ngoài chưa dịch, độ dài hợp lý.
"""
from __future__ import annotations

import re
import unicodedata

from .utils import unaccent, word_count

# ---------------------------------------------------------------- số

_NUM_RE = re.compile(r"(?<![A-Za-z0-9.,])(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\d])")
_CODE_RE = re.compile(r"\b([A-Za-z]{1,6}-?\d{1,4}[A-Za-z]?)\b")

_EN_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1000, "dozen": 12, "half": 0.5, "quarter": 0.25,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "double": 2, "twice": 2, "triple": 3,
    # tiếng Việt (bài nguồn tiếng Việt)
    "mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10,
}

_MULT_SRC = [
    (r"\s*(?:thousand|k\b|nghin|ngan|тыс)", 1e3), (r"\s*(?:million|mln|m\b|trieu|млн)", 1e6),
    (r"\s*(?:billion|bn|b\b|ty|ti|milliard|млрд)", 1e9), (r"\s*(?:trillion|tn|nghin ty|трлн)", 1e12),
    (r"\s*万", 1e4), (r"\s*億", 1e8), (r"\s*兆", 1e12), (r"\s*千", 1e3), (r"\s*亿", 1e8), (r"\s*만", 1e4), (r"\s*억", 1e8), (r"\s*조", 1e12),
]
_MULT_VI = [
    (r"\s*nghin ty", 1e12), (r"\s*(?:nghin|ngan)", 1e3), (r"\s*trieu", 1e6), (r"\s*(?:ty|ti)\b", 1e9),
]

_MONTHS = {
    1: ["january", "jan", "janvier", "1月", "января", "tháng 1"], 2: ["february", "feb", "fevrier", "2月", "февраля"],
    3: ["march", "mar", "mars", "3月", "марта"], 4: ["april", "apr", "avril", "4月", "апреля"],
    5: ["may", "mai", "5月", "мая"], 6: ["june", "jun", "juin", "6月", "июня"], 7: ["july", "jul", "juillet", "7月", "июля"],
    8: ["august", "aug", "aout", "8月", "августа"], 9: ["september", "sept", "sep", "septembre", "9月", "сентября"],
    10: ["october", "oct", "octobre", "10月", "октября"], 11: ["november", "nov", "novembre", "11月", "ноября"],
    12: ["december", "dec", "decembre", "12月", "декабря"],
}


def _readings(tok: str) -> set[float]:
    """Các cách đọc có thể của một chuỗi số (kiểu Việt hoặc kiểu Anh)."""
    t = tok.replace(" ", "")
    out: set[float] = set()
    for thou, dec in ((".", ","), (",", ".")):
        s = t
        parts = s.split(dec)
        if len(parts) > 2:
            continue
        intpart = parts[0]
        if thou in intpart:
            groups = intpart.split(thou)
            if not all(len(g) == 3 for g in groups[1:]):
                # dấu này không thể là phân cách nghìn
                continue
            intpart = "".join(groups)
        s2 = intpart + ("." + parts[1] if len(parts) == 2 else "")
        try:
            out.add(float(s2))
        except ValueError:
            pass
    return out


def _numbers(text: str, mults) -> tuple[set[float], set[float]]:
    """Trả về (giá trị mặt số, giá trị đã nhân đơn vị)."""
    plain: set[float] = set()
    scaled: set[float] = set()
    low = unaccent(text)
    for m in _NUM_RE.finditer(text):
        vals = _readings(m.group(1))
        plain |= vals
        scaled |= vals
        tail = low[m.end(): m.end() + 14] if len(low) == len(text) else ""
        tail_raw = text[m.end(): m.end() + 3]
        for pat, k in mults:
            if re.match(pat, tail) or re.match(pat, tail_raw):
                scaled |= {v * k for v in vals}
                break
    return plain, scaled


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    return abs(a - b) <= max(abs(a), abs(b)) * 0.006


def check_numbers(vi_text: str, src_text: str) -> list[str]:
    src_plain, src_scaled = _numbers(src_text, _MULT_SRC)
    low_src = unaccent(src_text)
    for w, v in _EN_WORDS.items():
        if re.search(rf"\b{w}\b", low_src):
            src_plain.add(float(v))
            src_scaled.add(float(v))
    src_all = src_plain | src_scaled
    # phần trăm: "half" ~ 50%, "a quarter" ~ 25%
    if "half" in low_src:
        src_all.add(50.0)
    bad: list[str] = []
    low_vi = unaccent(vi_text)
    for m in _NUM_RE.finditer(vi_text):
        tok = m.group(1)
        before = low_vi[max(0, m.start() - 6): m.start()]
        vals = _readings(tok)
        if not vals:
            continue
        # "tháng 12" -> chấp nhận nếu bài gốc có tên tháng tương ứng
        if before.endswith("thang ") and len(vals) == 1:
            mo = int(next(iter(vals))) if next(iter(vals)).is_integer() else 0
            if 1 <= mo <= 12 and (any(n in low_src for n in _MONTHS[mo]) or any(_close(mo, s) for s in src_all)):
                continue
        tail = low_vi[m.end(): m.end() + 12]
        scaled = set(vals)
        for pat, k in _MULT_VI:
            if re.match(pat, tail):
                scaled |= {v * k for v in vals}
                break
        if any(_close(v, s) for v in scaled for s in src_all):
            continue
        bad.append(tok)
    for m in _CODE_RE.finditer(vi_text):
        code = m.group(1)
        if code.lower().replace("-", "") not in low_src.replace("-", ""):
            bad.append(code)
    return sorted(set(bad))


# ---------------------------------------------------------------- tên riêng

_VI_LEAD = {"theo", "tai", "trong", "khi", "sau", "ong", "ba", "cho", "tu", "va", "cac", "nhung", "mot",
            "tin", "ngay", "thu", "phia", "hang", "cong", "ty", "tap", "doan", "bo", "truong", "tong", "thong",
            "chu", "tich", "pho", "giam", "doc", "ngai", "do", "o", "den", "vao", "cua", "voi", "boi", "la"}
_MULTI_CAP = re.compile(r"\b([A-Z][A-Za-z'’\-]+(?:\s+(?:[A-Z][A-Za-z'’\-]+|de|of|von|van|bin|al|la|le|du)){1,5})\b")
_ACRONYM = re.compile(r"\b([A-Z]{2,}[A-Za-z]*)\b")
_FOREIGN_WORD = re.compile(r"\b([A-Z]?[A-Za-z]*[fjwzFJWZ][A-Za-z]*)\b")


_CURRENCY = {"USD", "EUR", "GBP", "JPY", "CNY", "RMB", "KRW", "AUD", "RUB", "VND", "HKD", "TWD", "SGD", "CHF"}


def _norm(s: str) -> str:
    return re.sub(r"[\s\-’'.]+", " ", unaccent(s)).strip()


def _ascii_word(w: str) -> bool:
    return all(ord(c) < 128 for c in w)


def check_names(vi_text: str, src_text: str, pairs: list[dict], allowed: set[str]) -> list[str]:
    src_n = " " + _norm(src_text) + " "
    allowed_n = {_norm(a) for a in allowed} | {c.lower() for c in _CURRENCY}
    bad: list[str] = []

    def present(name: str) -> bool:
        n = _norm(name)
        if not n:
            return True
        if f" {n} " in src_n or n in allowed_n:
            return True
        # mọi từ đều có trong bài gốc (ví dụ tên đảo thứ tự)
        words = [w for w in n.split() if len(w) > 1]
        return bool(words) and all(f" {w} " in src_n or w in allowed_n for w in words)

    for p in pairs or []:
        goc = (p.get("goc") or "").strip()
        if goc and not present(goc):
            bad.append(goc)

    candidates: set[str] = set()
    for m in _MULTI_CAP.finditer(vi_text):
        seq = m.group(1)
        if not _ascii_word(seq.replace("’", "'")):
            continue
        words = seq.split()
        while words and unaccent(words[0]) in _VI_LEAD:
            words.pop(0)
        if len(words) >= 1:
            candidates.add(" ".join(words))
    for rx in (_ACRONYM, _FOREIGN_WORD):
        for m in rx.finditer(vi_text):
            w = m.group(1)
            if _ascii_word(w) and len(w) > 1:
                candidates.add(w)
    for c in candidates:
        if not present(c):
            bad.append(c)
    return sorted(set(bad))


# ---------------------------------------------------------------- tiếng nước ngoài, độ dài

_EN_STOP = {"the", "and", "of", "to", "is", "that", "for", "with", "was", "were", "are", "has", "have", "said", "from", "this", "will"}


def untranslated(vi_text: str, src_lang: str) -> str:
    if src_lang == "vi":
        return ""
    # bỏ phần trong ngoặc và trong ngoặc kép (trích dẫn/tên gốc được phép)
    t = re.sub(r"\([^)]*\)|“[^”]*”|\"[^\"]*\"", " ", vi_text)
    toks = re.findall(r"[A-Za-zÀ-ỹ]+", t)
    if toks:
        en = sum(1 for w in toks if w.lower() in _EN_STOP)
        if en / len(toks) > 0.03 and en >= 3:
            return f"còn {en} từ tiếng Anh thông dụng chưa dịch"
    cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", t))
    if cjk > 4:
        return f"còn {cjk} ký tự Nhật/Trung/Hàn chưa dịch"
    cyr = len(re.findall(r"[\u0400-\u04ff]", t))
    if cyr > 4:
        return f"còn {cyr} ký tự Kirin chưa dịch"
    return ""


def length_problem(body_words: int, max_words: int, min_words: int = 12) -> str:
    if body_words < min_words:
        return f"quá ngắn ({body_words} từ)"
    if body_words > max_words * 1.3 + 20:
        return f"quá dài ({body_words} từ, trần {max_words})"
    return ""


def full_text(article: dict) -> str:
    parts = [article.get("tieuDe", ""), article.get("sapo", "")]
    parts += article.get("noiDung", []) + article.get("diemChinh", [])
    parts += [f"{s.get('giaTri', '')} {s.get('yNghia', '')}" for s in article.get("soLieu", [])]
    return "\n".join(p for p in parts if p)


def run_checks(article: dict, src_text: str, src_lang: str, max_words: int, allowed: set[str],
               min_words: int = 12) -> dict:
    src_text = unicodedata.normalize("NFC", src_text)
    text = unicodedata.normalize("NFC", full_text(article))
    body_words = word_count(" ".join(article.get("noiDung", [])))
    fmt: list[str] = []
    if not article.get("tieuDe") or not article.get("noiDung"):
        fmt.append("thiếu tiêu đề hoặc nội dung")
    if lp := length_problem(body_words, max_words, min_words):
        fmt.append(lp)
    if ut := untranslated(text, src_lang):
        fmt.append(ut)
    return {
        "dinh_dang": fmt,
        "so": check_numbers(text, src_text),
        "ten": check_names(text, src_text, article.get("doiChieuTen", []), allowed),
    }
