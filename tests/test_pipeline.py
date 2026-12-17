"""Chạy thử toàn bộ lượt cập nhật với feed giả và AI giả (không gọi mạng, không tốn tiền)."""
import json
import shutil
from datetime import timedelta
from types import SimpleNamespace

import pytest

from scripts import pipeline, store
from scripts.ai import AIResult
from scripts.fetch import FeedResult, Item
from scripts.utils import DATA, now_utc

FED = ["fed", "interest rate", "cut", "powell"]
QUAKE = ["japan", "earthquake", "hokkaido", "tsunami"]


def make_item(src, country, title, desc, minutes_ago=30):
    return Item(nguon=src, quoc_gia=country, ngon_ngu="en", loai_nguon="nha_nuoc" if country == "CN" else "tu_nhan",
                uu_tien=1, the_loai_goc="Thời sự – Chính trị", loai_bai_mac_dinh="Tin",
                feed_url=f"https://{src}.example/rss", tieu_de_goc=title, link=f"https://{src}.example/{abs(hash(title))}",
                mo_ta=desc, toan_van="", thoi_gian_goc=now_utc() - timedelta(minutes=minutes_ago))


ITEMS = [
    make_item("bbc", "UK", "Fed cuts rates", "The Federal Reserve cut rates to 4.5%, Jerome Powell said."),
    make_item("npr", "US", "Powell: Fed lowers rates", "Fed Chair Jerome Powell announced a cut to 4.5% on Wednesday."),
    make_item("cgtn", "CN", "US Fed rate cut", "The US Federal Reserve lowered its rate to 4.5%, Powell said."),
    make_item("abc", "AU", "Fed cut lifts markets", "Markets rose after Jerome Powell's Fed cut rates to 4.5%."),
    make_item("yonhap", "KR", "Fed decision", "Powell said the Fed cut rates to 4.5% amid slowing inflation."),
    make_item("nhk", "JP", "Quake hits Hokkaido", "A magnitude 6.1 earthquake struck Hokkaido, no tsunami warning."),
    make_item("japantimes", "JP", "Hokkaido earthquake", "An earthquake of magnitude 6.1 hit Hokkaido; no tsunami."),
    make_item("tass", "RU", "Bad number story", "Officials said 12 people attended."),
]


CALLS = {"n": 0}


class FakeSummarizer:
    def __init__(self, *a, **k):
        self.cost_total = 0.0
        self.calls = 0
        self.tokens_in = self.tokens_out = 0
        self.provider = "fake"
        self.quota_out = False

    def length_limits(self, item):
        return 60, 5

    def summarize(self, item, feedback="", previous=None):
        self.calls += 1
        CALLS["n"] += 1
        self.cost_total += 0.001
        if "Bad number" in item.tieu_de_goc:
            body = ["Các quan chức cho biết 15 người đã tham dự."]  # số sai cố ý -> phải gắn "Cần kiểm tra"
            kw, pairs = ["officials", "meeting", "attend"], []
        elif "Hokkaido" in item.mo_ta:
            body = ["Trận động đất mạnh 6,1 độ xảy ra ở Hokkaido, không có cảnh báo sóng thần."]
            kw, pairs = QUAKE, [{"vi": "Hokkaido", "goc": "Hokkaido"}]
        else:
            body = ["Fed hạ lãi suất xuống 4,5%, theo ông Powell."]
            kw, pairs = FED, [{"vi": "Powell", "goc": "Powell"}]
        data = {"tieuDe": "Tiêu đề " + body[0][:30], "sapo": body[0], "noiDung": body, "diemChinh": body,
                "soLieu": [], "nhanVat": [], "diaDanh": [], "doiChieuTen": pairs, "theLoai": "Kinh tế vĩ mô",
                "doTinCay": 0.9, "the": ["thử"], "loaiBai": "Tin", "tuKhoaSuKien": kw}
        return AIResult(data, "fake-model", 0.001)


@pytest.fixture(autouse=True)
def clean_data(monkeypatch):
    shutil.rmtree(DATA, ignore_errors=True)
    DATA.mkdir(parents=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("scripts.ai.Summarizer", FakeSummarizer)
    monkeypatch.setattr(pipeline, "fetch_all", lambda *a, **k: [
        FeedResult({"ten": "x", "quoc_gia": "UK", "url": "u"}, True, list(ITEMS)),
        FeedResult({"ten": "dead", "quoc_gia": "FR", "url": "https://dead.example/rss"}, False, [], "HTTP 404"),
    ])
    yield


def run():
    return pipeline.run(SimpleNamespace())


def test_full_run_writes_data_and_groups_events():
    assert run() == 0
    latest = json.loads((DATA / "latest.json").read_text())
    cards = latest["bai"]
    assert len(cards) == len(ITEMS)
    groups = {}
    for c in cards:
        groups.setdefault(c["suKienId"], []).append(c)
    sizes = sorted(len(v) for v in groups.values())
    assert sizes == [1, 2, 5], sizes  # Fed (5 nguồn), động đất (2), bài lẻ (1)
    bad = [c for c in cards if c["canKiemTra"]]
    assert len(bad) == 1 and bad[0]["nguon"] == "tass"
    cn = [c for c in cards if c["quocGia"] == "CN"][0]
    assert cn["nhanNguon"] == "Truyền thông nhà nước"
    stats = json.loads((DATA / "stats.json").read_text())
    assert stats["luotChayGanNhat"]["nguonLoi"][0]["loi"] == "HTTP 404"
    assert (DATA / "index" / "jp.json").exists()
    assert (DATA / "index" / "kinh-te-vi-mo.json").exists()
    assert list(DATA.glob("search-*.json"))
    art = json.loads((DATA / "bai" / cards[0]["p"] / f"{cards[0]['id']}.json").read_text())
    assert art["link"].startswith("https://")


def test_second_run_does_not_retranslate():
    run()
    before = CALLS["n"]
    mtime = (DATA / "latest.json").stat().st_mtime_ns
    run()
    assert CALLS["n"] == before  # không gọi AI lần nào
    assert (DATA / "latest.json").stat().st_mtime_ns == mtime  # không ghi lại -> không commit


def test_cost_cap_stops_ai(monkeypatch):
    cfg = pipeline.load_config()
    cfg["ai"]["tran_chi_phi_moi_ngay_usd"] = 0.0
    monkeypatch.setattr(pipeline, "load_config", lambda: cfg)
    run()
    stats = json.loads((DATA / "stats.json").read_text())
    assert stats["vuotTranChiPhi"] is True
    assert stats["luotChayGanNhat"]["baiDang"] == 0


def test_no_key_falls_back_without_ai(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("GEMINI_API_KEY")
    run()
    latest = json.loads((DATA / "latest.json").read_text())
    assert all(c["cheDo"] == "goc" for c in latest["bai"])
    # khi có khóa trở lại, bài chưa dịch được nâng cấp
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    run()
    latest = json.loads((DATA / "latest.json").read_text())
    assert all(c["cheDo"] == "ai" for c in latest["bai"])


def test_quota_exhausted_defers_remaining(monkeypatch):
    from scripts.ai import QuotaExhausted

    class Limited(FakeSummarizer):
        def summarize(self, item, feedback="", previous=None):
            if self.calls >= 3:
                self.quota_out = True
                raise QuotaExhausted()
            return super().summarize(item, feedback, previous)

    monkeypatch.setattr("scripts.ai.Summarizer", Limited)
    cfg = pipeline.load_config()
    cfg["ai"]["gemini"]["so_luong_song_song"] = 1
    cfg["ai"]["so_luong_song_song"] = 1
    monkeypatch.setattr(pipeline, "load_config", lambda: cfg)
    run()
    first = len(json.loads((DATA / "latest.json").read_text())["bai"])
    assert 1 <= first < len(ITEMS)
    monkeypatch.setattr("scripts.ai.Summarizer", FakeSummarizer)
    run()  # lượt sau dịch nốt các bài còn lại
    assert len(json.loads((DATA / "latest.json").read_text())["bai"]) == len(ITEMS)
