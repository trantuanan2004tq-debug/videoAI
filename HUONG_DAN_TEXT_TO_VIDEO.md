# Hướng dẫn sử dụng Tab **🎬 Text → Video AI** (DoRa Studio v2.4.0)

> **Quy trình 0đ phát sinh & 100% an toàn tài khoản:**  
> **YouTube / Video gốc** → **DoRa đọc kịch bản & chia cảnh** → **Copy prompt sạch dán sang `muse.ai` / Google Flow đang đăng nhập sẵn trên trình duyệt của bạn** → **Tải clip về nạp lại DoRa tự lồng tiếng Việt (kể cả giọng Clone của chính bạn!) + gắn phụ đề + xuất MP4 hoàn chỉnh.**

DoRa Studio **KHÔNG** yêu cầu mật khẩu, **KHÔNG** đọc cookie và **KHÔNG** tự động bấm hộ trên tài khoản `muse.ai` hay Google Flow của bạn — tránh hoàn toàn nguy cơ khóa tài khoản và không phát sinh bất kỳ đồng phí API nào ngoài gói bạn đang có.

---

## 1. Chuẩn bị 1 lần duy nhất (2 phút)

1. **API Key AI miễn phí để chia cảnh** (chỉ cần nhập 1 lần ở **Tab 1 — Dịch & Lồng tiếng Video**):
   - Khuyên dùng **Gemini Free** (lấy miễn phí tại [aistudio.google.com/apikey](https://aistudio.google.com/apikey)) hoặc **Groq Free** ([console.groq.com/keys](https://console.groq.com/keys)) hoặc **Ollama** chạy offline trên máy.
   - DoRa tự động lưu key cục bộ tại `%LOCALAPPDATA%\DoRaStudio\` và dùng chung luôn cho Tab 2.
2. **Chọn giọng đọc tiếng Việt** (ở cột phải của **Tab 1**):
   - **Clone giọng — VieNeu-TTS Offline 0đ (Mới!):** Nạp 1 đoạn thu âm **5–10 giây** giọng của chính bạn (`📂 Nạp thu âm` hỗ trợ `.wav/.mp3/.m4a/.mp4`) hoặc bấm `🎙 Thu mic` trực tiếp trên Windows → AI nhân bản giọng bạn 100% offline trên CPU (chọn `Turbo 48k` cho chất lượng phòng thu hoặc `Nano Nhanh` nếu CPU yếu).
   - **Edge Neural (Miễn phí):** Giọng **Hoài My (Nữ)** hoặc **Nam Minh (Nam)** tự nhiên như người thật. Nếu Microsoft tạm quá tải, DoRa **tự động chuyển dự phòng sang Piper Offline** để không bao giờ bị gián đoạn giữa chừng.
   - **Piper Offline (67 giọng VIVOS / VAIS / 25h):** Không cần mạng, chạy siêu nhanh.
   - **FPT.AI / Viettel AI:** Hỗ trợ đầy đủ nếu bạn đã có key.
3. **Tài khoản `muse.ai` (hoặc Google Flow / PixVerse / Vidu)** đã đăng nhập sẵn trên trình duyệt mặc định (Chrome / Edge / Cốc Cốc) trên máy tính của bạn.

---

## 2. Quy trình 4 bước chi tiết (0đ phát sinh)

### Bước 1 — Đọc kịch bản từ YouTube & tự động chia cảnh
1. Chuyển sang tab **🎬 Text → Video AI** trên thanh tiêu đề.
2. Dán **link YouTube** (hoặc bấm **File** chọn video có sẵn trên máy) vào ô **Đọc kịch bản từ YouTube / Video**.
3. Chọn các thông số mong muốn:
   - **Số cảnh:** `Tự động` hoặc chọn cố định từ `3` đến `20` cảnh.
   - **Phong cách hình ảnh:** Điện ảnh (Cinematic), Hoạt hình 3D Pixar, Anime Nhật Bản, Chibi / Cổ trang Trung Quốc, Tài liệu / Review...
   - **Tỷ lệ khung hình:** `16:9` (YouTube ngang) hoặc `9:16` (TikTok / Shorts / Reels dọc).
   - **Giây / cảnh:** Chọn theo công cụ web bạn dùng — ví dụ `6s`, `8s` (Google Flow / Veo) hoặc `10s / 15s / 20s / 30s` (Muse Video 2). DoRa sẽ tự cân độ dài lời dẫn tiếng Việt (`~3 từ/giây`) khớp theo số giây này.
4. Bấm **✨ Đọc kịch bản & Chia cảnh**:
   - DoRa ưu tiên tải phụ đề YouTube (~3 giây); nếu video không có phụ đề sẽ tự dùng Whisper trích thoại.
   - AI tự tạo **Mô tả nhân vật cố định (`[CHARACTERS Description]`)**, từng thẻ cảnh có **Prompt hình ảnh tiếng Anh** và **Lời dẫn tiếng Việt (TTS & Phụ đề)**.
5. Bạn có thể **sửa trực tiếp** lời dẫn tiếng Việt, đổi thứ tự cảnh (`↑` `↓`), thêm/xóa cảnh ngay trên bảng.

---

### Bước 2 — Copy prompt sạch dán sang `muse.ai` / Google Flow
1. Bấm **🌐 Mở muse.ai** (hoặc **🌐 Flow**) trên thanh công cụ — DoRa mở trực tiếp trình duyệt mặc định đang đăng nhập sẵn tài khoản của bạn.
2. **Cách 1 (Khuyên dùng — làm từng cảnh trực tiếp):**
   - Trên từng thẻ cảnh `#1`, `#2`, `#3`..., bấm nút **📋 Copy**.
   - DoRa tự động ghép **Tiền tố chung (Prefix) + Mô tả nhân vật cố định + Prompt hình ảnh** và **loại bỏ hoàn toàn dòng `VOICE:` tiếng Việt** để AI tạo video không bao giờ bị hiện chữ rác hay hiểu nhầm prompt.
   - Sang tab `muse.ai` / Google Flow bấm `Ctrl+V` dán và tạo video, sau đó tải clip `.mp4` về máy (lưu thẳng vào `Downloads` hoặc một thư mục riêng).
3. **Cách 2 (Xuất tất cả prompt ra 1 file `.txt` sạch):**
   - Bấm **📋 Prompt sạch** trên thanh công cụ.
   - DoRa vừa xuất file `DoRa_Prompt_Sach_Muse.txt` (chỉ chứa phần prompt hình ảnh sạch, 0 dòng `VOICE:`), vừa copy sẵn vào clipboard để bạn dùng tiện lợi hoặc nạp sang các công cụ khác.

> **Mẹo giữ đồng nhất nhân vật:** Giữ nguyên ô **Mô tả nhân vật cố định** khi bấm **📋 Copy** — mọi cảnh đều tự mang theo ngoại hình, trang phục, ánh sáng của nhân vật chính nên nhân vật không bị biến dạng giữa các cảnh!

---

### Bước 3 — Nạp hàng loạt clip đã tải về DoRa
1. Sau khi tải các clip `.mp4` từ `muse.ai` / Google Flow về máy, bấm **📥 Nạp clip** trên thanh công cụ.
2. Chọn tất cả các clip vừa tải (`Ctrl+A` hoặc giữ `Ctrl`/`Shift` chọn nhiều file ngay trong thư mục `Downloads`).
3. DoRa tự động sắp xếp và khớp đúng clip vào Cảnh `#1`, `#2`, `#3`... theo **3 lớp nhận diện thông minh**:
   - **Ưu tiên 1 — Tên có đánh số cảnh:** `scene_1.mp4`, `scene_02.mp4`, `canh_3.mp4`, `cảnh 4.mp4`, `05_intro.mp4`, `10.mp4` (hiểu đúng thứ tự số tự nhiên: `2` đứng trước `10`, không bao giờ bị đảo `1, 10, 2`).
   - **Ưu tiên 2 — Tên trùng do trình duyệt tải liên tiếp:** `video.mp4`, `video (1).mp4`, `video (2).mp4`, ..., `video (10).mp4` (tự hiểu file gốc không ngoặc là cảnh đầu tiên, theo đúng thứ tự `(1) → (2) → (10)`).
   - **Ưu tiên 3 — Tên mã ngẫu nhiên (UUID của web):** ví dụ `muse_8f3a1c.mp4`, `flow_k2p9z.mp4` → tự xếp tăng dần theo **thời gian tải xuống** (tải cảnh 1 trước, cảnh 2 sau là khớp chuẩn 100%).
4. Nếu muốn thay lẻ 1 cảnh bất kỳ, bấm nút **📂 Clip** ngay trên thẻ cảnh đó. Bấm **▶ Xem** để kiểm tra nhanh từng clip.

> **Mẹo an toàn:** DoRa **KHÔNG BAO GIỜ** sửa hay ghi đè file clip gốc bạn đã tải về. Bạn có thể đổi giọng đọc, sửa lời dẫn tiếng Việt rồi bấm ghép lại bao nhiêu lần tùy thích!

---

### Bước 4 — Hậu kỳ tự động: Lồng tiếng Việt + Phụ đề + Xuất MP4 hoàn chỉnh
1. Kiểm tra 3 công tắc & mức âm ở góc trên bên phải:
   - **Lồng Việt (`Bật`):** Tự đọc lời dẫn tiếng Việt của từng cảnh bằng giọng bạn đã chọn ở Tab 1.
   - **Phụ đề (`Bật`):** Tự chia câu gọn đẹp (khớp khung ngang `16:9` lẫn dọc `9:16`), gắn phụ đề cứng sắc nét lên video và xuất thêm file `subtitle_vi.srt` để bạn chỉnh sửa thêm trên CapCut/Premiere nếu cần.
   - **Âm gốc (`25%` khuyến nghị):** Giữ nhẹ tiếng môi trường/nhạc nền gốc của clip `muse.ai` hoặc Google Flow phía sau giọng đọc tiếng Việt. Chọn `0%` nếu muốn tắt hẳn âm gốc của clip.
2. Bấm nút xanh **🎬 Ghép & Xuất MP4 (X/Y)**.
3. DoRa tự động xử lý toàn bộ hậu kỳ:
   - Kiểm tra lỗi file trước khi chạy (báo rõ cảnh nào bị hỏng nếu tải dở dang).
   - Đồng bộ chuẩn độ phân giải (`720p` / `1080p`), khung hình `24fps`, âm thanh stereo `44.1kHz`.
   - **Chống cắt chữ thông minh (Smart Auto-Fit):** Nếu lời đọc tiếng Việt hơi dài hơn độ dài clip gốc:
     - Lệch nhẹ (≤ 18%): tự tăng nhẹ tốc độ đọc (tối đa `1.18×`) vẫn nghe tự nhiên.
     - Dài hơn nữa: tự tăng nhẹ `1.15×` kết hợp **giữ êm khung hình cuối (`tpad`)** vừa đủ để đọc hết câu — **tuyệt đối không bao giờ bị cụt chữ cuối câu!**
4. Xong xuôi, bấm **▶ Xem kết quả** hoặc **📁 Thư mục** ngay trên thanh tiêu đề để xem video `final_merged.mp4` và file phụ đề `subtitle_vi.srt`!

---

## 3. Mẹo làm video dài 5–10 phút theo chế độ **Hybrid 0 đồng**

Với video dài 5–10 phút (~40–60 cảnh), nếu tạo 100% bằng video AI web sẽ tốn nhiều lượt credit. Bạn có thể kết hợp **Chế độ Hybrid** có sẵn trong DoRa Studio:

1. Chọn các cảnh **mở đầu (Hook)**, **cao trào**, **nhân vật biểu cảm** (khoảng 20–30% số cảnh) → tạo video chuyển động thật trên `muse.ai` / Google Flow rồi dùng **📂 Clip** nạp vào đúng các thẻ cảnh đó.
2. Chọn nhà cung cấp **Pollinations (Free)** ở ô trên phải (hoặc **Nano Banana 3** dùng Gemini key).
3. Bấm **▶ Tạo API (N)** → DoRa tự phát hiện các cảnh đã có clip và hỏi:
   - **Chọn CÓ:** DoRa **giữ nguyên 100% clip `muse.ai` bạn đã nạp**, chỉ tự động sinh ảnh AI + chuyển động Ken Burns cho những cảnh còn trống (tự co giãn thời lượng khớp đúng lời dẫn tiếng Việt!), sau đó tự lồng tiếng + phụ đề + ghép toàn bộ thành 1 file `final_merged.mp4` liền mạch!

---

## 4. Lưu & Mở lại dự án Storyboard

- Bấm **Lưu DA** (góc trên bảng kịch bản) để lưu toàn bộ kịch bản, mô tả nhân vật, lời dẫn tiếng Việt và đường dẫn các clip đã nạp ra file `.dora.json`.
- Lần sau mở app, bấm **Mở DA** là tiếp tục chỉnh sửa hoặc đổi giọng xuất lại ngay mà không phải làm lại từ đầu.

---

## 5. Xử lý các lỗi thường gặp

| Tình huống / Thông báo lỗi | Nguyên nhân | Cách khắc phục nhanh |
|---|---|---|
| `Chưa có API Key AI để phân tích kịch bản chia cảnh` | Chưa nhập key AI miễn phí | Sang **Tab 1**, chọn **Gemini Free** (hoặc **Groq**), dán key miễn phí và bấm **✓ Test kết nối**, rồi quay lại Tab 2. |
| `Cảnh #X: Tệp video rỗng (0 KB)` hoặc `không mở được` | File tải từ web chưa xong (`.crdownload`) hoặc bị đứt mạng | Tải lại đúng clip đó trên `muse.ai`, sau đó bấm **📂 Clip** ngay trên thẻ Cảnh `#X` để thay. |
| `Cảnh báo: Edge Neural tạm lỗi → tự động dự phòng sang Piper` | Máy chủ Microsoft Edge TTS tạm nghẽn | **Không cần làm gì** — DoRa đã tự chuyển sang giọng Piper Offline để xuất video hoàn tất không bị dừng. |
| Clip từ `muse.ai` bị xếp sai thứ tự khi bấm **📥 Nạp clip** | Tải không theo thứ tự 1 → 2 → 3 và tên file là mã ngẫu nhiên | Đặt tên đánh số `1.mp4, 2.mp4, 3.mp4...` trước khi nạp, hoặc bấm nút **↑ / ↓** / **📂 Clip** trên từng thẻ để chỉnh lại. |
| Video xuất ra có tiếng gốc hơi to lấn giọng Việt | Clip gốc từ Google Flow / `muse.ai` có tiếng nền lớn | Giảm ô **Âm gốc** xuống `15%` hoặc `0%`, rồi bấm **🎬 Ghép & Xuất MP4** lần nữa (mất vài giây, không ảnh hưởng clip gốc). |
| YouTube báo không tải được phụ đề | Video bị giới hạn độ tuổi / không mở phụ đề | DoRa tự chuyển sang Whisper đọc âm thanh; nếu YouTube chặn tải, dán file `cookies.txt` ở Tab 1 hoặc tải video về rồi bấm **File** ở Tab 2. |

---

*Mẹo nhỏ:* Trong phần mềm DoRa Studio, bạn luôn có thể bấm nút **📖 Hướng dẫn** màu vàng ở góc phải thanh công cụ Tab 2 để mở nhanh tài liệu này bất cứ lúc nào ngay cả khi không có mạng!
