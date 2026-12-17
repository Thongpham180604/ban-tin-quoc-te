"""Tạo dữ liệu MẪU (giả) để thử giao diện trên máy. Không dùng cho web thật.

Chạy: BANTIN_DATA=/tmp/demo-data python -m tests.make_demo_data
"""
import random
from datetime import timedelta

from scripts import store
from scripts.utils import DATA, iso, load_config, now_utc, short_hash

random.seed(7)
cfg = load_config()
cats = [t["ten"] for t in cfg["the_loai"]]
srcs = {"VN": ["VnExpress", "Tuổi Trẻ"], "US": ["NPR", "CNBC"], "UK": ["BBC News", "The Guardian"], "FR": ["France 24", "RFI"],
        "RU": ["TASS", "RT"], "CN": ["CGTN", "China Daily"], "JP": ["NHK", "The Japan Times"], "KR": ["Yonhap", "The Korea Times"],
        "AU": ["ABC News (Australia)", "SBS News"]}
state_src = {"TASS", "RT", "CGTN", "China Daily"}
events = [
    ("Ngân hàng trung ương hạ lãi suất 0,25 điểm phần trăm", "Kinh tế vĩ mô", ["lãi suất", "lạm phát"]),
    ("Hội nghị thượng đỉnh khí hậu kết thúc với cam kết mới", "Môi trường – Khí hậu", ["khí hậu"]),
    ("Động đất mạnh 6,1 độ làm rung chuyển miền bắc", "Xã hội", ["thiên tai"]),
    ("Hãng chip công bố bộ xử lý AI thế hệ mới", "Công nghệ – AI", ["AI", "chip"]),
]
now = now_utc()
arts = []
st = store.State()
for i in range(160):
    q = random.choice(list(srcs))
    src = random.choice(srcs[q])
    ev = random.random() < 0.25
    if ev:
        e = random.choice(events)
        title, cat, tags = e[0] + f" (bản tin {src})", e[1], e[2]
    else:
        cat = random.choice(cats)
        title = f"Tin mẫu số {i}: {cat.lower()} tại {cfg['quoc_gia'][q]['ten']} có diễn biến mới"
        tags = ["mẫu"]
    t = now - timedelta(minutes=random.randint(5, 60 * 70))
    aid = short_hash(f"demo{i}")
    a = {"id": aid, "nguon": src, "quocGia": q, "ngonNguGoc": "en", "thoiGianGoc": iso(t), "thoiGianCapNhat": iso(now),
         "tieuDe": title, "sapo": "Đây là dữ liệu mẫu để thử giao diện, không phải tin thật. Đoạn sapo dài khoảng hai câu để kiểm tra bố cục thẻ bài.",
         "noiDung": ["Đây là đoạn nội dung mẫu thứ nhất, dùng để kiểm tra kiểu chữ, khoảng cách dòng và độ rộng cột đọc trên các cỡ màn hình khác nhau.",
                     "Đoạn thứ hai có một trích dẫn ngắn: “Chúng tôi đang theo dõi sát tình hình”, người phát ngôn nói. Con số minh họa là 4,5% và 1.200 người.",
                     "Đoạn cuối nêu bối cảnh của sự kiện theo nguồn tin, giữ giọng văn trung lập."],
         "diemChinh": ["Ý chính thứ nhất của bài mẫu", "Ý chính thứ hai có số liệu 4,5%", "Ý chính thứ ba về bối cảnh"],
         "soLieu": [{"giaTri": "4,5%", "yNghia": "con số minh họa"}, {"giaTri": "1.200", "yNghia": "số người tham gia"}],
         "nhanVat": ["Nguyễn Văn A", "Jerome Powell"], "diaDanh": ["Hà Nội", "Washington"], "doiChieuTen": [],
         "theLoai": cat, "the": tags, "loaiBai": "Bình luận" if cat == "Bình luận" else random.choice(["Tin"] * 5 + ["Phân tích"]),
         "nhanNguon": "Truyền thông nhà nước" if src in state_src else None, "doTinCay": 0.9,
         "canKiemTra": random.random() < 0.05, "cheDo": "ai", "chiMoTa": random.random() < 0.7,
         "link": f"https://example.com/{aid}", "p": store.day_path(t),
         "tuKhoaSuKien": e[0].split()[:4] if ev else [f"x{i}", f"y{i}", f"z{i}"]}
    if ev:
        a["tuKhoaSuKien"] = [["fed", "rate", "cut", "powell"], ["climate", "summit", "pledge", "cop"], ["earthquake", "magnitude", "north", "quake"], ["chip", "processor", "launch", "nvidia"]][events.index(e)]
    a["suKienId"] = store.assign_event(a, st)
    arts.append(a)
days = store.save_articles(arts, cfg)
store.build_indexes(cfg, st, days)
from scripts.utils import write_json
write_json(DATA / "stats.json", {"capNhat": iso(now), "tranChiPhiNgayUSD": 1.0, "vuotTranChiPhi": False,
    "theoNgay": {now.strftime("%Y-%m-%d"): {"chiPhiUSD": 0.0123, "soBai": 160, "soGoiAI": 170, "soLuot": 5, "baiLoi": 2}},
    "luotChayGanNhat": {"thoiGian": iso(now), "giay": 48.2, "baiThuDuoc": 600, "baiMoiCanXuLy": 40, "baiDang": 36, "baiLoi": 1,
                        "chiPhiUSD": 0.004, "cheDo": "ai", "canhBao": "", "nguonLoi": [{"nguon": "Le Monde", "quocGia": "FR", "url": "x", "loi": "HTTP 403"}]},
    "lichSuLuotChay": []}, compact=False)
print("ok", len(arts), DATA)
