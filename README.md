# Bản Tin Quốc Tế

Web đọc tin bằng **tiếng Việt**, tự cập nhật **mỗi giờ** bằng GitHub Actions. Tin lấy qua RSS công khai từ các báo của **9 quốc gia** (Việt Nam, Mỹ, Anh, Pháp, Nga, Trung Quốc, Nhật Bản, Hàn Quốc, Úc), được AI **tóm lược** bằng tiếng Việt (mặc định Google Gemini gói miễn phí; có thể chuyển sang Claude trả phí), kiểm tra số liệu và tên riêng tự động, rồi đăng lên **GitHub Pages**.

- Mục lục lọc theo **thể loại**, **quốc gia**, **thời gian** (1 giờ / hôm nay / 7 ngày / chọn ngày), **loại bài**; kết hợp được nhiều bộ lọc, bộ lọc nằm trên URL để chia sẻ.
- Trang chủ: Tin nổi bật (sự kiện nhiều nước đưa tin), Bản tin nhanh, Mới nhất (tự tải thêm khi cuộn), Theo thể loại, Hôm nay ở… 9 nước.
- Trang bài: Điểm chính, nội dung tóm lược, bảng số liệu, "Cùng sự kiện" để so sánh góc nhìn, nguồn và giờ đăng gốc (giờ Việt Nam), lưu bài, chia sẻ, sao chép, **nghe bài** (đọc to bằng giọng tiếng Việt của máy), báo lỗi dịch.
- Tìm kiếm gõ **không dấu** được, chạy hoàn toàn trên trình duyệt.
- Sáng / Giấy cũ / Tối, 4 cỡ chữ, phông có chân hoặc không chân, yêu thích, bài đã lưu, làm mờ bài đã đọc, xuất/nhập cài đặt.
- Cài lên màn hình chính như ứng dụng (PWA), đọc khi mất mạng, tự báo "Có N tin mới" mỗi 15 phút.
- Không tài khoản, không cookie, không quảng cáo, không script theo dõi. Phông chữ nhúng sẵn.

## Cấu trúc

```
config.yaml           Cấu hình: tên web, trần chi phí, mô hình AI, thể loại, quốc gia, thời gian lưu trữ
sources.yaml          Danh sách nguồn RSS (thêm/bớt nguồn ở đây)
glossary.yaml         Bảng thuật ngữ, tên Trung Quốc kèm âm Hán Việt
scripts/
  pipeline.py         Lượt chạy mỗi giờ: thu thập -> lọc mới -> AI -> kiểm tra -> ghi dữ liệu
  fetch.py            Đọc RSS song song (timeout, thử lại, tôn trọng robots.txt)
  ai.py               Gọi Gemini hoặc Claude API, trả JSON theo schema
  verify.py           Kiểm tra số liệu, tên riêng, tiếng nước ngoài sót, độ dài
  store.py            Chống trùng, gộp sự kiện, ghi file JSON, dọn dẹp
  build_site.py       Dựng thư mục _site để đăng GitHub Pages
web/                  Giao diện (HTML/CSS/JS thuần, không thư viện ngoài)
data/                 Dữ liệu tin do workflow tạo ra (đừng sửa tay)
tests/                Kiểm thử tự động
.github/workflows/    update.yml (mỗi giờ) và test.yml
```

Dữ liệu sinh ra trong `data/`:

| File | Nội dung |
|---|---|
| `latest.json` | Thẻ tin 48 giờ gần nhất (trang chủ) |
| `YYYY/MM/DD.json` | Lưu trữ theo ngày (tiêu đề, sapo, nhãn) |
| `bai/YYYY/MM/DD/<id>.json` | Bài đầy đủ (giữ N ngày, mặc định 90) |
| `index/<the-loai>.json`, `index/<quoc-gia>.json` | Chỉ mục theo thể loại, quốc gia (30 ngày) |
| `search-YYYY-MM.json` | Chỉ mục tìm kiếm theo tháng |
| `stats.json` | Số bài, chi phí ước tính theo ngày, các lượt chạy, nguồn lỗi |
| `failed.json` | Bài xử lý lỗi (để xem lại) |
| `state.json` | Trạng thái chống trùng (không đưa lên web) |

Văn bản gốc của bài báo **không** được lưu trong repo; chỉ lưu bản tóm lược và đường link gốc.

## Cài đặt từng bước

1. **Để repo ở chế độ công khai (Public)** – khuyến nghị. Vào *Settings → General → Danger Zone → Change visibility → Public*.
   Repo công khai được chạy GitHub Actions miễn phí không giới hạn phút và dùng GitHub Pages miễn phí. Nếu muốn giữ riêng tư, cần gói GitHub Pro/Team để có Pages, và mỗi tháng chỉ có 2.000 phút Actions (chạy mỗi giờ khoảng 1–2 phút/lượt, tức 750–1.500 phút/tháng).
   Khóa API luôn nằm trong Secrets, không lộ ra dù repo công khai.
2. **Bật GitHub Pages:** *Settings → Pages → Build and deployment → Source: **GitHub Actions***.
3. **Lấy khóa AI** (chọn một):
   - **Gemini – miễn phí (mặc định):** vào https://aistudio.google.com, đăng nhập Google, bấm *Get API key → Create API key*. Không cần thẻ thanh toán. Gói miễn phí có giới hạn số lượt mỗi phút/ngày (xem trong AI Studio) và Google được dùng nội dung gửi lên để cải thiện sản phẩm (tin báo là nội dung công khai nên ít rủi ro).
   - **Claude – trả phí:** vào https://platform.claude.com, *API Keys → Create Key*, nạp tiền và đặt hạn mức tháng trong *Billing*. Sau đó sửa `config.yaml`: `ai.nha_cung_cap: anthropic`.
4. **Đặt khóa vào GitHub Secrets:** *Settings → Secrets and variables → Actions → New repository secret*. Tên `GEMINI_API_KEY` (nếu dùng Gemini) hoặc `ANTHROPIC_API_KEY` (nếu dùng Claude), giá trị là khóa vừa tạo. Tuyệt đối không ghi khóa vào file trong repo.
5. **Kiểm tra nguồn:** *Actions → Cập nhật tin → Run workflow →* chọn `kiem-tra-nguon`. Mở lượt chạy, phần *Summary* có bảng: feed nào hoạt động, bao nhiêu bài trong 48 giờ, feed nào lỗi.
6. **Chạy cập nhật lần đầu:** *Run workflow →* `cap-nhat`. Sau 1–3 phút, web có ở `https://<tên-tài-khoản>.github.io/ban-tin-quoc-te/`. Từ đó workflow tự chạy mỗi giờ vào phút 17.
7. Xem tình trạng bất kỳ lúc nào ở trang **Trạng thái hệ thống** trên web (chi phí hôm nay, các lượt chạy, nguồn lỗi).

### Chạy trên máy (tùy chọn)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q tests                         # kiểm thử, không tốn tiền
python -m scripts.pipeline --kiem-tra-nguon       # kiểm tra feed
GEMINI_API_KEY=... python -m scripts.pipeline     # một lượt cập nhật thật
python -m scripts.build_site && python -m http.server -d _site 8000
```

## Chi phí

- **GitHub:** miễn phí với repo công khai (Actions + Pages). GitHub Pages có giới hạn mềm khoảng 10 lần dựng mỗi giờ và 100 GB băng thông mỗi tháng; web này đăng tối đa 1 lần mỗi giờ và chỉ khi có bài mới.
- **Không dùng Netlify để đăng mỗi giờ** (mỗi lần đăng tốn 15 credit, 720 lần/tháng vượt xa mọi gói).
- **AI – Gemini (mặc định): $0.** Gói miễn phí giới hạn số lượt mỗi ngày, nên trần mặc định là 20 bài/giờ (`ai.gemini.tran_bai_moi_gio`). Khi hết lượt trong ngày, bài còn lại được để sang lượt sau, web vẫn chạy bình thường.
- **AI – Claude (tùy chọn):** dùng `claude-haiku-5-5` (giá $0,10 / 1 triệu token vào, $0,50 / 1 triệu token ra). Một bài tóm lược từ phần mô tả RSS tốn khoảng 2.000 token vào và 700–1.000 token ra, tức **khoảng $0,0006 – $0,001 một bài**. Với trần mặc định 36 bài/giờ, tối đa khoảng 860 bài/ngày ≈ **$0,5 – $0,9 mỗi ngày**, tức khoảng **$15 – $27 mỗi tháng** nếu ngày nào cũng chạm trần. Bài có toàn văn dài (từ 900 từ) dùng `claude-sonnet-5-5` (đắt hơn khoảng 20 lần), hiện chưa nguồn nào bật toàn văn.
- **Trần bắt buộc** (sửa trong `config.yaml`, mục `ai`):
  - `tran_bai_moi_gio` (mặc định 36), `tran_bai_moi_quoc_gia_moi_gio` (mặc định 6);
  - `tran_chi_phi_moi_ngay_usd` (mặc định 1,00): chạm trần thì dừng dịch tới hết ngày UTC, ghi log và tự mở Issue.
  - Chi phí ước tính từng ngày nằm trong `data/stats.json` và trang Trạng thái hệ thống. Số liệu thật xem ở trang Usage của Claude Console.

## Cấu hình thường dùng (`config.yaml`)

| Mục | Ý nghĩa |
|---|---|
| `ten_web` | Tên hiển thị của web |
| `ai.bat` | `false` để tắt AI (xem phương án không AI bên dưới) |
| `ai.mo_hinh_thuong`, `ai.mo_hinh_manh` | Mô hình cho bài thường / bài dài |
| `ai.do_dai_muc_tieu` | Độ dài tóm lược khi có toàn văn: 150 (ngắn), 250 (vừa), 400 (dài) |
| `ai.khi_sai_so_lieu` | `gan_nhan` (đăng kèm nhãn "Cần kiểm tra") hoặc `bo_qua` (không đăng) |
| `luu_tru.so_ngay_giu_chi_tiet` | Số ngày giữ bài chi tiết (30 / 90 / 365). Cũ hơn chỉ giữ tiêu đề và sapo |
| `hien_thi.hien_link_nguon_mac_dinh` | Hiện link bài gốc ở mục "Nguồn" (người đọc vẫn tự bật/tắt trong Cài đặt) |
| `repo_bao_loi` | Repo nhận báo lỗi dịch; để trống để ẩn nút |
| `the_loai` | Danh sách thể loại (tên, mã, màu nhấn) |

Sửa xong, commit lên nhánh `main`: workflow tự dựng lại web.

## Thêm / bớt nguồn báo (`sources.yaml`)

Mỗi feed một dòng:

```yaml
- {ten: NHK, quoc_gia: JP, ngon_ngu: ja, loai_nguon: cong_cong, uu_tien: 1,
   url: "https://www.nhk.or.jp/rss/news/cat0.xml", the_loai_goc: "Thời sự – Chính trị"}
```

- `quoc_gia`: VN, US, UK, FR, RU, CN, JP, KR, AU.
- `loai_nguon`: `tu_nhan`, `cong_cong`, hoặc `nha_nuoc` (tự gắn nhãn "Truyền thông nhà nước").
- `toan_van: true` **chỉ** khi điều khoản của báo cho phép dùng toàn văn có trong feed. Mặc định chỉ tóm lược phần mô tả, bài sẽ ghi "Tóm lược từ phần mô tả của nguồn".
- `uu_tien`: 1 (cao) đến 3; khi chạm trần số bài, nguồn ưu tiên cao được dịch trước.
- `loai_bai_mac_dinh: Bình luận` cho feed chuyên mục ý kiến.
- `bat: false` để tạm tắt.

Trước khi thêm nguồn mới: đọc điều khoản sử dụng của báo, rồi chạy `kiem-tra-nguon` để xem feed có hoạt động không. Không thêm nguồn phải vượt tường phí hay lách chặn.

## Phương án không có AI

Đặt `ai.bat: false` (hoặc không đặt khóa AI). Web chỉ hiện tiêu đề và phần mô tả gốc của RSS, gắn nhãn **"Chưa dịch"**. Có thể bật dịch máy bằng một máy chủ **LibreTranslate** của bạn (`dich_may.bat: true`, `dich_may.libretranslate_url`, khóa trong secret `LIBRETRANSLATE_API_KEY`), bài sẽ gắn nhãn **"Dịch máy"**. Khi bật lại AI, các bài chưa dịch trong 48 giờ được tự dịch lại.

## Kiểm tra chất lượng tự động

- Mọi con số trong bản tiếng Việt phải có trong bài gốc (tính cả quy đổi 4.5% ↔ 4,5%, 1,200 ↔ 1.200, 2.5bn ↔ 2,5 tỷ, 3億 ↔ 300 triệu).
- Tên người, tổ chức, địa danh: AI phải chép kèm dạng gốc; hệ thống đối chiếu với bài gốc. Tên Latin xuất hiện trong bản dịch mà không có trong bài gốc bị coi là lỗi.
- Không sót tiếng Anh/Nhật/Trung/Hàn/Nga chưa dịch; độ dài hợp lý; JSON hợp lệ.
- Lỗi thì AI sửa lại 1 lần; vẫn sai số liệu/tên thì gắn nhãn "Cần kiểm tra" (hoặc bỏ, tùy cấu hình); lỗi định dạng thì đưa vào `data/failed.json`.
- `tests/` có kiểm thử cài sẵn lỗi (đổi một con số thì phải bị bắt), chống trùng, gộp 5 nguồn cùng sự kiện, chạm trần chi phí, thiếu khóa API.

## Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| Web hiện "Chưa dịch" ở mọi bài | Chưa đặt `GEMINI_API_KEY` (hoặc `ANTHROPIC_API_KEY` nếu dùng Claude), hoặc `ai.bat: false`. Xem cảnh báo ở trang Trạng thái hệ thống |
| Workflow lỗi `AuthenticationError` hoặc "Khóa GEMINI_API_KEY không hợp lệ" | Khóa API sai hoặc đã thu hồi: tạo khóa mới, cập nhật secret |
| Trang Trạng thái báo "hết hạn mức gói AI" | Gói Gemini miễn phí hết lượt trong ngày; tự tiếp tục hôm sau. Giảm `ai.gemini.tran_bai_moi_gio` nếu xảy ra thường xuyên |
| Issue "[Tự động] 3 lượt cập nhật liên tiếp bị lỗi" | Mở link lượt chạy trong Issue, xem bước bị đỏ. Sửa xong thì đóng Issue |
| Issue "Vượt trần chi phí" | Bình thường nếu có nhiều tin; tăng `tran_chi_phi_moi_ngay_usd` hoặc giảm `tran_bai_moi_gio` |
| Một nguồn báo lỗi (HTTP 403/404) | Feed đổi địa chỉ hoặc chặn: chạy `kiem-tra-nguon`, sửa `url` hoặc đặt `bat: false` |
| Bước deploy lỗi "Pages not enabled" | Làm lại bước 2 (Source: GitHub Actions). Repo riêng tư cần gói trả phí |
| Không thấy tin mới trên web | Trình duyệt giữ bản cũ tối đa 10 phút; web tự kiểm tra mỗi 15 phút và hiện "Có N tin mới" |
| Repo phình to | Giảm `so_ngay_giu_chi_tiet` (ví dụ 30) |
| Lượt chạy gần 5 phút | Giảm `tran_bai_moi_gio` hoặc tăng `ai.so_luong_song_song` |

## Bản quyền và nguyên tắc

- Không đăng lại hoặc dịch nguyên văn bài báo. Mỗi bài là bản tóm lược do AI viết lại, ghi rõ tên báo, thời gian đăng gốc và lưu link gốc.
- Chỉ dùng RSS/API công khai, tôn trọng robots.txt, User-Agent ghi rõ tên web, không vượt tường phí, không giả dạng trình duyệt.
- Không tải lại ảnh của báo; web dùng hình minh họa SVG tự vẽ theo thể loại.
- Phông chữ: Be Vietnam Pro, Source Serif 4, Playfair Display (SIL Open Font License 1.1).
