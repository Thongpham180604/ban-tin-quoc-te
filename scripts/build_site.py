"""Dựng thư mục _site để đăng lên GitHub Pages: giao diện (web/) + dữ liệu (data/)."""
from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path

from .utils import DATA, ROOT, load_config, load_yaml, write_json

SKIP_DATA = {"state.json"}  # trạng thái nội bộ, không đưa lên web


def main(out: str = "_site") -> int:
    cfg = load_config()
    dst = ROOT / out
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ROOT / "web", dst)

    site_cfg = {
        "tenWeb": cfg.get("ten_web", "Bản Tin Quốc Tế"),
        "moTa": cfg.get("mo_ta", ""),
        "repoBaoLoi": cfg.get("repo_bao_loi") or "",
        "giuChiTietNgay": int((cfg.get("luu_tru") or {}).get("so_ngay_giu_chi_tiet", 90)),
        "hienLinkMacDinh": bool((cfg.get("hien_thi") or {}).get("hien_link_nguon_mac_dinh", True)),
        "quocGia": [{"ma": k, "ten": v["ten"], "co": v["co"]} for k, v in cfg["quoc_gia"].items()],
        "theLoai": [{"ten": t["ten"], "ma": t["ma"], "mau": t["mau"]} for t in cfg["the_loai"]],
    }
    write_json(dst / "config.json", site_cfg)
    sources = [{k: s.get(k) for k in ("ten", "quoc_gia", "ngon_ngu", "loai_nguon", "toan_van", "uu_tien", "url")}
               | {"bat": s.get("bat", True)} for s in load_yaml("sources.yaml").get("nguon", [])]
    write_json(dst / "sources.json", sources)

    if DATA.exists():
        shutil.copytree(DATA, dst / "data", ignore=lambda d, names: [n for n in names if n in SKIP_DATA])
    else:
        (dst / "data").mkdir()

    # phiên bản cache của service worker = băm nội dung giao diện
    h = hashlib.sha1()
    for f in sorted((ROOT / "web").rglob("*")):
        if f.is_file():
            h.update(f.read_bytes())
    h.update((dst / "config.json").read_bytes())
    sw = dst / "sw.js"
    sw.write_text(sw.read_text(encoding="utf-8").replace("__VERSION__", h.hexdigest()[:10]), encoding="utf-8")
    (dst / ".nojekyll").write_text("")
    # tiêu đề trang theo tên web
    idx = dst / "index.html"
    idx.write_text(idx.read_text(encoding="utf-8").replace("Bản Tin Quốc Tế", site_cfg["tenWeb"]), encoding="utf-8")
    print(f"Đã dựng {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
