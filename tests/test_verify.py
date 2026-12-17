from scripts.verify import check_names, check_numbers, run_checks, untranslated

SRC = ("The Federal Reserve cut its benchmark interest rate by 0.25 percentage point to 4.5%, "
       "Fed Chair Jerome Powell said on December 17 in Washington. Inflation rose to 3.1% in November, "
       "while the economy added 227,000 jobs. The bank's balance sheet stands at $6.9 trillion. "
       "Two officials dissented. \"We are well positioned,\" Powell said.")

GOOD = {
    "tieuDe": "Fed hạ lãi suất xuống 4,5%",
    "sapo": "Cục Dự trữ Liên bang Mỹ (Fed) hạ lãi suất cơ bản 0,25 điểm phần trăm xuống 4,5%.",
    "noiDung": [
        "Theo Chủ tịch Fed Jerome Powell, phát biểu ngày 17 tháng 12 tại Washington, lãi suất giảm 0,25 điểm phần trăm.",
        "Lạm phát tháng 11 tăng lên 3,1%, nền kinh tế có thêm 227.000 việc làm. Bảng cân đối kế toán ở mức 6.900 tỷ USD.",
        "Hai quan chức phản đối. “Chúng tôi đang ở vị thế tốt”, ông Powell nói.",
    ],
    "diemChinh": ["Lãi suất còn 4,5%"],
    "soLieu": [{"giaTri": "4,5%", "yNghia": "lãi suất"}],
    "doiChieuTen": [{"vi": "Jerome Powell", "goc": "Jerome Powell"}, {"vi": "Washington", "goc": "Washington"}],
}


def test_good_summary_passes():
    r = run_checks(GOOD, SRC, "en", 200, {"Fed"})
    assert r["so"] == [], r
    assert r["ten"] == [], r
    assert r["dinh_dang"] == [], r


def test_planted_number_error_is_caught():
    bad = dict(GOOD)
    bad["noiDung"] = [GOOD["noiDung"][0], GOOD["noiDung"][1].replace("3,1%", "3,4%")] + GOOD["noiDung"][2:]
    r = run_checks(bad, SRC, "en", 200, {"Fed"})
    assert "3,4" in r["so"]


def test_planted_thousands_error_is_caught():
    bad = dict(GOOD)
    bad["noiDung"] = [GOOD["noiDung"][1].replace("227.000", "272.000")]
    assert "272.000" in check_numbers("\n".join(bad["noiDung"]), SRC)


def test_scaled_units_match():
    assert check_numbers("Bảng cân đối ở mức 6,9 nghìn tỷ USD.", SRC) == []
    assert check_numbers("Bảng cân đối ở mức 6.900 tỷ USD.", SRC) == []
    assert check_numbers("Doanh thu đạt 2,5 tỷ USD.", "Revenue reached $2.5bn.") == []
    assert check_numbers("Thiệt hại 300 triệu yên.", "被害額は3億円に上った。") == []


def test_invented_name_is_caught():
    bad = check_names("Bộ trưởng Janet Yellen cho biết.", SRC, [], set())
    assert "Janet Yellen" in bad


def test_wrong_goc_pair_is_caught():
    bad = check_names("Ông Powell", SRC, [{"vi": "Powell", "goc": "Jerome H. Powell Jr"}], set())
    assert bad


def test_untranslated_english_detected():
    assert untranslated("The central bank said that the rate was cut and the economy is strong.", "en")
    assert not untranslated("Ngân hàng trung ương cho biết lãi suất đã giảm.", "en")


def test_vietnamese_source_names():
    src = "Thủ tướng Phạm Minh Chính chủ trì phiên họp tại Hà Nội ngày 16/12 với 120 đại biểu."
    vi = "Thủ tướng Phạm Minh Chính chủ trì phiên họp tại Hà Nội với 120 đại biểu."
    assert check_numbers(vi, src) == []
    assert check_names(vi, src, [{"vi": "Phạm Minh Chính", "goc": "Phạm Minh Chính"}], set()) == []
