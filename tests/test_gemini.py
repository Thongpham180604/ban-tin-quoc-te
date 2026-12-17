"""Kiểm tra lớp gọi Gemini với phản hồi giả (không gọi mạng)."""
import json
from datetime import datetime, timezone

import pytest

from scripts.ai import QuotaExhausted, Summarizer, gemini_schema
from scripts.fetch import Item
from scripts.utils import load_config

ITEM = Item(nguon="BBC News", quoc_gia="UK", ngon_ngu="en", loai_nguon="cong_cong", uu_tien=1,
            the_loai_goc="Thế giới – Quan hệ quốc tế", loai_bai_mac_dinh="Tin", feed_url="u",
            tieu_de_goc="Fed cuts rates", link="https://x.example/a", mo_ta="The Fed cut rates to 4.5%.",
            toan_van="", thoi_gian_goc=datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc))
DATA = {"tieuDe": "Fed hạ lãi suất", "sapo": "Fed hạ lãi suất xuống 4,5%.", "noiDung": ["Fed hạ lãi suất xuống 4,5%."],
        "diemChinh": ["Lãi suất 4,5%"], "soLieu": [], "nhanVat": ["Fed"], "diaDanh": [], "doiChieuTen": [],
        "theLoai": "Kinh tế vĩ mô", "doTinCay": 0.9, "the": [], "loaiBai": "Tin", "tuKhoaSuKien": ["fed", "rate", "cut"]}


class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


def make(monkeypatch, responses):
    cfg = load_config()
    cfg["ai"]["nha_cung_cap"] = "gemini"
    cfg["ai"]["gemini"]["gian_cach_giay"] = 0
    s = Summarizer(cfg, [t["ten"] for t in cfg["the_loai"]], {})
    sent = []

    def post(url, json=None, timeout=None):
        sent.append((url, json))
        return responses.pop(0)
    monkeypatch.setattr(s.session, "post", post)
    monkeypatch.setattr("scripts.ai.time.sleep", lambda *_: None)
    return s, sent


def ok_body(data):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(data, ensure_ascii=False)}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 300}}


def test_schema_has_no_additional_properties():
    assert "additionalProperties" not in json.dumps(gemini_schema({"a": {"additionalProperties": False, "b": [1]}}))


def test_gemini_success(monkeypatch):
    s, sent = make(monkeypatch, [Resp(200, ok_body(DATA))])
    r = s.summarize(ITEM)
    assert r.data["tieuDe"] == "Fed hạ lãi suất"
    assert r.cost == 0.0 and s.calls == 1
    url, body = sent[0]
    assert "gemini-flash-latest:generateContent" in url
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "additionalProperties" not in json.dumps(body["generationConfig"]["responseSchema"])


def test_gemini_retry_feedback_uses_model_role(monkeypatch):
    s, sent = make(monkeypatch, [Resp(200, ok_body(DATA))])
    s.summarize(ITEM, feedback="sai số", previous=DATA)
    roles = [c["role"] for c in sent[0][1]["contents"]]
    assert roles == ["user", "model", "user"]


def test_gemini_daily_quota_stops(monkeypatch):
    s, _ = make(monkeypatch, [Resp(429, {"error": {"message": "Quota exceeded for metric GenerateRequestsPerDay"}})])
    with pytest.raises(QuotaExhausted):
        s.summarize(ITEM)
    assert s.quota_out


def test_gemini_minute_limit_retries(monkeypatch):
    s, _ = make(monkeypatch, [Resp(429, {"error": {"message": "PerMinute"}}), Resp(200, ok_body(DATA))])
    assert s.summarize(ITEM).data is not None


def test_gemini_bad_key_raises(monkeypatch):
    s, _ = make(monkeypatch, [Resp(403, {"error": {"message": "API key not valid"}})])
    with pytest.raises(PermissionError):
        s.summarize(ITEM)
