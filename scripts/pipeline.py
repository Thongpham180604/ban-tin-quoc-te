"""Lượt chạy mỗi giờ: thu thập -> lọc mới -> tóm lược AI -> kiểm tra -> ghi dữ liệu.

Chạy:  python -m scripts.pipeline                 (lượt cập nhật bình thường)
       python -m scripts.pipeline --kiem-tra-nguon (chỉ kiểm tra feed, in bảng kết quả)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

import requests

from . import store
from .fetch import FeedResult, Item, fetch_all
from .utils import (DATA, iso, load_config, load_yaml, log, normalize_url, now_utc, read_json, setup_logging,
                    short_hash, title_key, word_count, write_json)
from .verify import run_checks

NHAN_NHA_NUOC = "Truyền thông nhà nước"


def item_keys(it: Item) -> list[str]:
    return ["u:" + short_hash(normalize_url(it.link), 16), "t:" + title_key(it.tieu_de_goc)]


def base_article(it: Item, now_s: str) -> dict:
    art_id = short_hash(normalize_url(it.link))
    return {
        "id": art_id, "nguon": it.nguon, "quocGia": it.quoc_gia, "ngonNguGoc": it.ngon_ngu,
        "thoiGianGoc": iso(it.thoi_gian_goc), "thoiGianCapNhat": now_s,
        "nhanNguon": NHAN_NHA_NUOC if it.loai_nguon == "nha_nuoc" else None,
        "link": it.link, "chiMoTa": it.chi_co_mo_ta, "p": store.day_path(it.thoi_gian_goc),
        "suKienId": art_id,
    }


# ---------------------------------------------------------------- không có AI

def machine_translate(text: str, src: str, cfg: dict) -> str | None:
    mt = cfg.get("dich_may") or {}
    url = mt.get("libretranslate_url")
    if not (mt.get("bat") and url and text):
        return None
    try:
        r = requests.post(url, json={"q": text, "source": src, "target": "vi", "format": "text",
                                     "api_key": os.environ.get("LIBRETRANSLATE_API_KEY", "")}, timeout=20)
        r.raise_for_status()
        return r.json().get("translatedText")
    except (requests.RequestException, ValueError) as ex:
        log.warning("Dịch máy lỗi: %s", type(ex).__name__)
        return None


def no_ai_article(it: Item, cfg: dict, now_s: str) -> dict:
    a = base_article(it, now_s)
    desc_words = it.mo_ta.split()
    desc = " ".join(desc_words[:70]) + (" …" if len(desc_words) > 70 else "")
    mode = "goc"
    title, sapo = it.tieu_de_goc, desc
    if it.ngon_ngu == "vi":
        mode = "vi"
    else:
        t2 = machine_translate(title, it.ngon_ngu, cfg)
        s2 = machine_translate(desc, it.ngon_ngu, cfg) if desc else ""
        if t2:
            title, sapo, mode = t2, (s2 or ""), "dich-may"
    a.update({
        "tieuDe": title, "sapo": sapo, "noiDung": [], "diemChinh": [], "soLieu": [], "nhanVat": [], "diaDanh": [],
        "theLoai": it.the_loai_goc, "the": [], "loaiBai": it.loai_bai_mac_dinh, "doTinCay": 0.0,
        "canKiemTra": False, "cheDo": mode,
    })
    return a


# ---------------------------------------------------------------- có AI

def process_ai(it: Item, summ, cfg: dict, categories: list[str], allowed: set[str], now_s: str) -> tuple[dict | None, dict]:
    """Trả về (bài, thông tin). Bài None nghĩa là thất bại -> failed.json."""
    acfg = cfg["ai"]
    mx, mn = summ.length_limits(it)
    src_text = f"{it.tieu_de_goc}\n{it.noi_dung_goc}"
    info = {"chiPhi": 0.0, "loi": "", "thuLai": False}
    res = summ.summarize(it)
    info["chiPhi"] += res.cost
    checks = None
    for attempt in range(2):
        if res.data is None:
            if attempt == 0 and not res.refusal:
                res = summ.summarize(it)
                info["chiPhi"] += res.cost
                info["thuLai"] = True
                continue
            info["loi"] = res.error
            return None, info
        checks = run_checks(res.data, src_text, it.ngon_ngu, mx, allowed, mn)
        problems = []
        if checks["dinh_dang"]:
            problems.append("Lỗi định dạng: " + "; ".join(checks["dinh_dang"]))
        if checks["so"]:
            problems.append("Các con số không có trong văn bản gốc: " + ", ".join(checks["so"]))
        if checks["ten"]:
            problems.append("Các tên riêng không có trong văn bản gốc (hoặc trường 'goc' chép sai): " + ", ".join(checks["ten"]))
        if not problems or attempt == 1:
            break
        prev = res.data
        res = summ.summarize(it, feedback="\n".join(problems), previous=prev)
        info["chiPhi"] += res.cost
        info["thuLai"] = True

    data = res.data
    if data is None:
        info["loi"] = res.error
        return None, info
    if checks["dinh_dang"]:
        info["loi"] = "; ".join(checks["dinh_dang"])
        return None, info
    mismatch = checks["so"] + checks["ten"]
    if mismatch and acfg.get("khi_sai_so_lieu", "gan_nhan") == "bo_qua":
        info["loi"] = "sai số liệu/tên riêng: " + ", ".join(mismatch)
        return None, info

    a = base_article(it, now_s)
    the_loai = data.get("theLoai")
    if the_loai not in categories or float(data.get("doTinCay") or 0) < acfg.get("nguong_tin_cay_phan_loai", 0.5):
        the_loai = it.the_loai_goc
    loai_bai = data.get("loaiBai") or it.loai_bai_mac_dinh
    if it.loai_bai_mac_dinh == "Bình luận":
        loai_bai = "Bình luận"
    if loai_bai == "Bình luận":
        the_loai = "Bình luận" if "Bình luận" in categories else the_loai
    a.update({
        "tieuDe": data["tieuDe"].strip(), "sapo": data["sapo"].strip(),
        "noiDung": [p.strip() for p in data["noiDung"] if p.strip()],
        "diemChinh": [p.strip() for p in data["diemChinh"] if p.strip()][:5],
        "soLieu": data.get("soLieu") or [], "nhanVat": data.get("nhanVat") or [], "diaDanh": data.get("diaDanh") or [],
        "doiChieuTen": data.get("doiChieuTen") or [],
        "theLoai": the_loai, "the": (data.get("the") or [])[:3], "loaiBai": loai_bai,
        "doTinCay": round(float(data.get("doTinCay") or 0), 2),
        "canKiemTra": bool(mismatch), "loiKiemTra": mismatch[:10],
        "tuKhoaSuKien": data.get("tuKhoaSuKien") or [],
        "cheDo": "ai", "moHinh": res.model,
    })
    return a, info


# ---------------------------------------------------------------- chọn bài

def select_items(items: list[Item], cfg: dict) -> list[Item]:
    acfg = cfg["ai"]
    if acfg.get("nha_cung_cap") == "gemini":
        acfg = {**acfg, **(acfg.get("gemini") or {})}
    total_cap = int(acfg.get("tran_bai_moi_gio", 36))
    per_country = int(acfg.get("tran_bai_moi_quoc_gia_moi_gio", 6))
    items = sorted(items, key=lambda i: (i.uu_tien, -i.thoi_gian_goc.timestamp()))
    # xoay vòng giữa các quốc gia để nước nào cũng có bài
    by_country: dict[str, list[Item]] = defaultdict(list)
    for it in items:
        by_country[it.quoc_gia].append(it)
    chosen: list[Item] = []
    rnd = 0
    while len(chosen) < total_cap:
        added = False
        for q in sorted(by_country):
            lst = by_country[q]
            if rnd < len(lst) and rnd < per_country and len(chosen) < total_cap:
                chosen.append(lst[rnd])
                added = True
        if not added:
            break
        rnd += 1
    return chosen


# ---------------------------------------------------------------- lượt chạy

def run(args) -> int:
    t_start = time.monotonic()
    cfg = load_config()
    sources = load_yaml("sources.yaml").get("nguon", [])
    glossary = load_yaml("glossary.yaml")
    categories = [c["ten"] for c in cfg["the_loai"]]
    allowed = set(categories) | {q["ten"] for q in cfg["quoc_gia"].values()}
    for k, v in (glossary.get("thuat_ngu") or {}).items():
        allowed |= {k, v}
    for k, v in (glossary.get("ten_trung_quoc") or {}).items():
        allowed |= {k, v}
    allowed |= {"AI", "GDP", "CEO", "USD", "EU", "UN", "Fed", "OK", "TV", "IT", "COVID", "COVID-19"}

    now = now_utc()
    now_s = iso(now)
    deadline = t_start + int(cfg.get("gioi_han_thoi_gian_chay_giay", 270))
    state = store.State()
    stats = read_json(DATA / "stats.json", {})
    today = now.strftime("%Y-%m-%d")
    days = stats.get("theoNgay", {})
    td = days.setdefault(today, {"chiPhiUSD": 0.0, "soBai": 0, "soGoiAI": 0, "soLuot": 0, "baiLoi": 0})

    # 1. Thu thập
    results: list[FeedResult] = fetch_all(sources, cfg)
    all_items = [it for r in results for it in r.items]

    # 2. Lọc mới (theo URL chuẩn hóa + mã băm tiêu đề), chống trùng trong cùng lượt
    acfg = cfg["ai"]
    key_err = ""
    ai_on = bool(acfg.get("bat", True))
    from .ai import key_env
    if ai_on and not os.environ.get(key_env(cfg)):
        key_err = f"chưa đặt {key_env(cfg)} -> chạy chế độ không AI"
        log.warning(key_err)
        ai_on = False
    cost_cap = float(acfg.get("tran_chi_phi_moi_ngay_usd", 1.0))
    cost_exceeded = ai_on and td["chiPhiUSD"] >= cost_cap
    if cost_exceeded:
        log.warning("Đã chạm trần chi phí ngày (%.3f/%.2f USD): dừng dịch AI tới hết ngày UTC", td["chiPhiUSD"], cost_cap)

    fresh: list[Item] = []
    seen_now: set[str] = set()
    for it in all_items:
        keys = item_keys(it)
        if any(k in seen_now for k in keys):
            continue
        prev = state.lookup(keys)
        if prev and (prev["m"] == "ai" or not ai_on or cost_exceeded or prev["m"] == "loi"):
            continue  # đã xử lý (bài chưa AI sẽ được nâng cấp khi có AI)
        seen_now.update(keys)
        fresh.append(it)
    log.info("Thu được %d bài, %d bài mới cần xử lý", len(all_items), len(fresh))

    new_articles: list[dict] = []
    failed: list[dict] = []
    summ = None
    run_cost = 0.0
    if ai_on and not cost_exceeded and fresh:
        from .ai import Summarizer
        summ = Summarizer(cfg, categories, glossary)
        chosen = select_items(fresh, cfg)
        log.info("Dịch %d bài bằng %s (trần %d/giờ)", len(chosen), summ.provider, acfg.get("tran_bai_moi_gio"))
        workers = int(((acfg.get("gemini") or {}) if summ.provider == "gemini" else acfg).get("so_luong_song_song", 8))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {}
            for it in chosen:
                futs[ex.submit(_guarded, process_ai, it, summ, cfg, categories, allowed, now_s, deadline,
                               td["chiPhiUSD"], cost_cap)] = it
            for f in as_completed(futs):
                it = futs[f]
                art, info = f.result()
                run_cost += info.get("chiPhi", 0.0)
                if info.get("boQua"):
                    continue  # hết giờ hoặc chạm trần: để lượt sau
                if art is None:
                    failed.append({"thoiGian": now_s, "nguon": it.nguon, "quocGia": it.quoc_gia, "link": it.link,
                                   "tieuDeGoc": it.tieu_de_goc, "loi": info.get("loi", "")})
                    state.mark(item_keys(it), "loi", short_hash(normalize_url(it.link)), now_s)
                else:
                    new_articles.append(art)
                    state.mark(item_keys(it), "ai", art["id"], now_s)
        if summ.cost_total + td["chiPhiUSD"] >= cost_cap and summ.cost_total > 0:
            cost_exceeded = True
        if summ.quota_out:
            key_err = "hết hạn mức gói AI (miễn phí) trong lượt này; bài còn lại để lượt sau"
    elif not ai_on:
        for it in fresh:
            prev = state.lookup(item_keys(it))
            if prev:
                continue
            art = no_ai_article(it, cfg, now_s)
            new_articles.append(art)
            state.mark(item_keys(it), art["cheDo"], art["id"], now_s)

    # 3. Gộp sự kiện
    for a in new_articles:
        a["suKienId"] = store.assign_event(a, state)

    # 4. Ghi dữ liệu
    changed_days = store.save_articles(new_articles, cfg) if new_articles else set()
    removed = store.cleanup(cfg)
    if new_articles or removed or not (DATA / "latest.json").exists():
        store.build_indexes(cfg, state, changed_days)

    if failed:
        old = read_json(DATA / "failed.json", [])
        write_json(DATA / "failed.json", (failed + old)[:300], compact=False)

    # 5. Thống kê
    feed_errors = [{"nguon": r.src["ten"], "quocGia": r.src["quoc_gia"], "url": r.src["url"], "loi": r.error}
                   for r in results if not r.ok]
    run_secs = round(time.monotonic() - t_start, 1)
    td["chiPhiUSD"] = round(td["chiPhiUSD"] + run_cost, 5)
    td["soBai"] += len(new_articles)
    td["soGoiAI"] += summ.calls if summ else 0
    td["soLuot"] += 1
    td["baiLoi"] += len(failed)
    for k in sorted(days)[:-30]:
        days.pop(k, None)
    run_info = {
        "thoiGian": now_s, "giay": run_secs, "baiThuDuoc": len(all_items), "baiMoiCanXuLy": len(fresh),
        "baiDang": len(new_articles), "baiLoi": len(failed), "chiPhiUSD": round(run_cost, 5),
        "tokenVao": summ.tokens_in if summ else 0, "tokenRa": summ.tokens_out if summ else 0,
        "cheDo": "ai" if ai_on else "khong-ai", "canhBao": key_err,
        "theoNguon": dict(Counter(f"{a['nguon']} [{a['quocGia']}]" for a in new_articles)),
        "theoTheLoai": dict(Counter(a["theLoai"] for a in new_articles)),
        "nguonLoi": feed_errors,
    }
    history = ([run_info] + stats.get("lichSuLuotChay", []))[:72]
    stats = {
        "capNhat": now_s, "tenWeb": cfg.get("ten_web"), "tranChiPhiNgayUSD": cost_cap,
        "vuotTranChiPhi": cost_exceeded, "theoNgay": days, "luotChayGanNhat": run_info,
        "lichSuLuotChay": history,
    }
    state.prune()
    state.fail_streak = 0
    state.save()
    if new_articles or removed or failed or not (DATA / "stats.json").exists():
        write_json(DATA / "stats.json", stats, compact=False)

    log.info("Xong trong %.1fs: %d bài mới, %d lỗi, chi phí %.4f USD (hôm nay %.4f USD)",
             run_secs, len(new_articles), len(failed), run_cost, td["chiPhiUSD"])
    _gh_output(changed="true" if (new_articles or removed) else "false",
               cost_exceeded="true" if cost_exceeded else "false",
               new_count=str(len(new_articles)))
    _gh_summary(run_info, results)
    return 0


def _guarded(fn, it, summ, cfg, categories, allowed, now_s, deadline, cost_before, cost_cap):
    from .ai import QuotaExhausted
    if time.monotonic() > deadline or summ.quota_out:
        return None, {"boQua": True}
    if cost_before + summ.cost_total >= cost_cap and cost_cap > 0 and summ.cost_total + cost_before > 0:
        return None, {"boQua": True}
    try:
        return fn(it, summ, cfg, categories, allowed, now_s)
    except QuotaExhausted:
        return None, {"boQua": True}
    except Exception as ex:  # noqa: BLE001
        import anthropic
        if isinstance(ex, (anthropic.AuthenticationError, PermissionError)):
            log.error("Khóa API không hợp lệ")
            raise
        log.exception("Lỗi xử lý bài %s", it.link)
        return None, {"loi": f"{type(ex).__name__}: {ex}"[:200]}


def _gh_output(**kv) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")


def _gh_summary(run_info: dict, results: list[FeedResult]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [f"### Lượt chạy {run_info['thoiGian']}",
             f"- Thời gian: {run_info['giay']} giây · Chế độ: {run_info['cheDo']} {run_info['canhBao']}",
             f"- Bài thu được: {run_info['baiThuDuoc']} · mới: {run_info['baiMoiCanXuLy']} · đăng: {run_info['baiDang']} · lỗi: {run_info['baiLoi']}",
             f"- Chi phí AI ước tính: {run_info['chiPhiUSD']} USD", ""]
    if run_info["nguonLoi"]:
        lines.append("**Nguồn lỗi:** " + "; ".join(f"{e['nguon']} [{e['quocGia']}]: {e['loi']}" for e in run_info["nguonLoi"]))
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def check_feeds() -> int:
    cfg = load_config()
    sources = load_yaml("sources.yaml").get("nguon", [])
    results = fetch_all(sources, cfg, include_disabled=True)
    rows = ["| Quốc gia | Nguồn | Bật | Kết quả | Mục trong feed | Bài 48h | Mới nhất | Có toàn văn trong feed | Giây |",
            "|---|---|---|---|---|---|---|---|---|"]
    out = []
    for r in results:
        s = r.src
        rows.append(f"| {s['quoc_gia']} | {s['ten']} | {'có' if s.get('bat', True) else 'tắt'} | "
                    f"{'OK' if r.ok else 'LỖI: ' + r.error} | {r.total_entries} | {len(r.items)} | {r.newest} | "
                    f"{'có' if r.has_full_content else 'không'} | {r.seconds:.1f} |")
        out.append({"quocGia": s["quoc_gia"], "nguon": s["ten"], "url": s["url"], "bat": s.get("bat", True),
                    "ok": r.ok, "loi": r.error, "soMuc": r.total_entries, "bai48h": len(r.items),
                    "moiNhat": r.newest, "coToanVan": r.has_full_content, "giay": round(r.seconds, 1)})
    table = "\n".join(rows)
    print(table)
    write_json(DATA / "feed-check.json", {"thoiGian": iso(now_utc()), "ketQua": out}, compact=False)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("### Kiểm tra nguồn\n\n" + table + "\n")
    return 0


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--kiem-tra-nguon", action="store_true")
    args = p.parse_args()
    if args.kiem_tra_nguon:
        return check_feeds()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
