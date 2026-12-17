# DoRa Studio v2.0 — Windows x64

Chuyển video tiếng Trung sang tiếng Việt tự động: nhận URL hoặc file video, nhận diện lời thoại, dịch bằng AI local, lồng tiếng bằng giọng Việt đã chọn, tách/giữ nhạc nền, đồng bộ timeline, tạo SRT và xuất MP4 Full HD. Dùng MarianMT để dịch trên máy mà không cần API key. Nghe thử giọng luôn dùng Piper trên máy.

Đây là mã nguồn cùng công cụ build cho Windows x64. Muốn dùng chức năng chọn giọng, hãy chạy hoặc build từ nhánh `feature/voice-selection`.

## 1. Cách dễ nhất: tạo installer trên GitHub Actions

1. Giải nén ZIP. Tạo repository GitHub riêng tư nếu muốn. Đưa toàn bộ file/thư mục trong `DoRa_Studio_v2.0` lên repository, **bao gồm thư mục ẩn `.github/workflows`**.
2. Trên GitHub mở **Actions → Build DoRa Studio Windows installer → Run workflow** và chọn nhánh `feature/voice-selection`. Có thể cần bật Actions trong Settings. GitHub-hosted Windows runner sẽ cài dependency, tải FFmpeg, chạy test, tạo EXE launcher và installer bằng Inno Setup.
3. Khi workflow thành công, tải artifact `DoRaStudio-Windows-x64`, giải nén, kiểm tra `SHA256.txt` nếu cần rồi chạy `DoRaStudio_Setup_2.0_x64.exe`.
4. Cài đặt cho user hiện tại, mở DoRa Studio từ Start menu. Không cần cài Python hoặc FFmpeg riêng trên máy sử dụng. Lần đầu xử lý cần Internet tải AI models. GitHub Actions có hạn mức/chi phí tùy tài khoản và kích thước artifact.

Workflow chưa được chạy trong môi trường này. Nếu thất bại, xem log bước tương ứng. Không có cam kết build thành công trên mọi Windows.

## 2. Tự build trên Windows

Yêu cầu: Windows 10/11 x64, Python 3.11 x64 bản đầy đủ từ python.org (có Tcl/Tk, pip), Inno Setup 6 mới (>= 6.3), Internet, ít nhất khoảng 15 GB trống cho build, thêm dung lượng cho mô hình/video. Nếu thiếu DLL MSVC, cài Microsoft Visual C++ 2015–2022 Redistributable x64 từ Microsoft. Không dùng Python Microsoft Store hoặc bản embeddable làm môi trường build.

Có thể cài tool build bằng Terminal (chỉ trên máy build):

```powershell
winget install --id Python.Python.3.11 -e
winget install --id JRSoftware.InnoSetup -e
```

Mở terminal mới hoặc nhấp đúp `BUILD_EXE.bat`. Script tạo `dist/DoRaStudio/` gồm launcher EXE, CPython riêng, toàn bộ thư viện AI CPU, FFmpeg và app. Inno Setup đóng gói thành `release/DoRaStudio_Setup_2.0_x64.exe` kèm SHA256. Không copy riêng launcher EXE khỏi thư mục portable: nó cần runtime và app bên cạnh.

Nếu Python không có launcher `py`, dùng đường dẫn thật:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_windows.ps1 -Python 'C:\Python311\python.exe'
```

Chỉ build bản portable (không Inno Setup): thêm `-SkipInstaller`. Chạy `dist\DoRaStudio\DoRaStudio.exe`. Build tải các gói từ PyPI, PyTorch CPU và gyan.dev; phiên bản dependency có range, danh sách đã resolve lưu trong `dependencies.lock.txt`. Máy build cần mạng; không phải bản offline installer đầy đủ mô hình. Bộ cài chưa ký số, Windows có thể cảnh báo; kiểm tra nguồn và hash trước khi chạy, không tắt bảo mật hệ thống.

## 3. Chạy mã nguồn để phát triển

Python 3.11 x64, FFmpeg có filter subtitles (libass), nằm trong PATH hoặc `tools/bin/`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## 4. Sử dụng

- Dán một hoặc nhiều URL (mỗi dòng một URL, có thể dán trực tiếp đoạn chia sẻ có chứa link) hoặc bấm **Thêm video từ máy**. URL chỉ hoạt động nếu yt-dlp hỗ trợ và nền tảng cho phép; với Douyin/Bilibili/TikTok cần đăng nhập có thể chọn file **Cookies yt-dlp (tùy chọn)** định dạng Netscape `.txt`. Nếu vẫn lỗi, chọn file video đã tải hợp lệ. Không có công cụ vượt DRM hay giới hạn truy cập.
- Chọn thư mục xuất, mặc định `Videos/DoRaStudio`. Whisper `small` là mặc định; `base` nhanh hơn; `medium` có thể chính xác hơn nhưng nặng.
- Giữ nhạc nền mặc định, âm lượng 35%; vùng che dưới mặc định 0%. Có thể đặt 10–20% để che vùng phụ đề dính cứng, nhưng sẽ che cả hình. Đây là dải đen cố định, không dùng OCR, không xóa watermark. Mặc định xuất bản có phụ đề cứng; tích **Xuất thêm bản sạch** nếu cần cả `video_vi_clean.mp4`.
- Bấm **Bắt đầu xử lý**. Tác vụ chạy lần lượt, lỗi một video không ngăn video tiếp theo. Bấm **Dừng** để kết thúc bước hiện tại và hủy các video còn lại. Thanh trạng thái hiển thị tên bước và thời gian đã chạy ở bước đó. Tỷ lệ phần trăm là ước lượng theo công đoạn.
- **Xem video** mở video thành phẩm bằng trình phát mặc định của Windows. **Lịch sử** xem các tác vụ đã chạy. Mỗi video có thư mục riêng, không ghi đè bản gốc.

### Chọn và nghe thử giọng

Bản thử nghiệm 2.0.5 thêm `voices.py`. Khi phát hành lần đầu, cần build bộ cài Windows đầy đủ (runtime 3) vì bộ cập nhật cũ không chấp nhận module mới. Các bản cùng runtime sau đó có thể dùng bản vá nhanh.

1. Chọn **Giọng đọc**. Để dịch offline sau khi tải mô hình, chọn **MarianMT** ở phần dịch. Với VIVOS, chọn thêm **Người đọc** từ 01 đến 65. Đổi mô hình sẽ đặt lại người đọc về 01.
2. Bấm **Nghe thử** để nghe một câu tiếng Việt trên thiết bị âm thanh mặc định của Windows. Bạn có thể thử trước khi chọn video. Bấm **Dừng** nếu muốn hủy tải hoặc dừng phát. Nghe thử giữ nguyên video đã xuất và không tạo dòng lịch sử.
3. Bấm **Bắt đầu xử lý**. DoRa dùng cùng giọng cho mọi video trong lượt chạy. DoRa nhớ giọng đã chọn khi bạn đóng và mở lại ứng dụng. Khi hoàn thành, mở `voice.json` trong thư mục kết quả để xem mã giọng, mã người đọc và phiên bản mô hình. Mã nội bộ của VIVOS từ 0 đến 64 tương ứng với số 01 đến 65 trên giao diện.

| Mô hình | Người đọc | Tần số âm gốc | Dung lượng tải gần đúng | Dữ liệu huấn luyện theo thẻ mô hình |
| --- | ---: | ---: | ---: | --- |
| VAIS 1000 (mặc định) | 1 | 22.050 Hz | 63 MB | CC BY 4.0 |
| 25 Hours | 1 | 16.000 Hz | 63 MB | Chưa rõ giấy phép |
| VIVOS | 65 | 16.000 Hz | 28 MB | CC BY-NC-SA 4.0, phi thương mại |

Lần đầu cần Internet để tải mô hình đã chọn. Cả 65 người đọc của VIVOS dùng chung một bộ tệp. DoRa đối chiếu tệp với [danh mục Piper](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/voices.json) và tải lại tệp thiếu hoặc hỏng khi có mạng. Nếu cần dùng offline, hãy nghe thử trước với từng mô hình cần dùng. Nhận giọng, dịch và tách nhạc có bộ nhớ đệm riêng.

Xem nguồn dữ liệu và điều kiện sử dụng trong [THIRD_PARTY.md](THIRD_PARTY.md) trước khi phân phối hoặc dùng cho nội dung thương mại.

## 5. Luồng xử lý / file đầu ra

Nguồn → yt-dlp (URL) hoặc file local → FFmpeg WAV → Faster Whisper → MarianMT → Demucs (giữ nhạc nền) → Piper (giọng đã chọn) → FFmpeg mix + render.

| File | Nội dung |
| --- | --- |
| video_vi_sub.mp4 | Video H.264/AAC, giọng Việt + nhạc nền + phụ đề cứng (nếu bật) |
| video_vi_clean.mp4 | Video lồng tiếng, không có phụ đề Việt cứng (nếu bật hoặc tắt phụ đề cứng) |
| subtitle_vi.srt / subtitle_zh.srt | Phụ đề Việt / Trung |
| voice_vi.wav | Giọng Việt đã căn thời gian, mono 24.000 Hz |
| voice.json | Mô hình, người đọc, phiên bản và tần số âm đầu ra |
| background.wav | Nhạc nền đã tách (nếu bật) |
| audio_mix.wav | Track phối hoàn chỉnh |
| transcript.json | Mốc thời gian và lời thoại Trung/Việt |
| process.log | Nhật ký FFmpeg/yt-dlp/Demucs. Khi xử lý dở, xem trong `_work` |
| progress.jsonl | Tên bước cuối cùng và các mốc tiến độ |
| worker.log | Thông báo của thư viện và chi tiết sự cố trong các tiến trình xử lý |
| error.log | Tóm tắt lỗi, bước gặp sự cố và mã thoát nếu tiến trình dừng bất thường |

Video ngang 1920×1080; dọc 1080×1920; vuông 1080×1080. Giữ tỷ lệ hình, pad đen nếu khác tỷ lệ mục tiêu. Không crop mất nội dung. Vùng che tùy chọn áp dụng cả hai bản xuất. Nếu nguồn chất lượng thấp, upscale không phục hồi chi tiết.

Lịch sử tại `%LOCALAPPDATA%\DoRaStudio\history.sqlite3`, cache model tại `%LOCALAPPDATA%\DoRaStudio\models` (trừ khi đã cấu hình HF_HOME/TORCH_HOME). Gỡ ứng dụng không xóa kết quả/cache. `_work` được giữ khi lỗi/dừng để chẩn đoán; khi thành công sẽ tự xóa. Xóa thủ công thư mục lỗi khi không còn cần.

### Khi ứng dụng dừng giữa chừng

DoRa chạy lần lượt ba tiến trình riêng cho nhận dạng, dịch và dựng video để giải phóng bộ nhớ giữa các bước. Nếu một tiến trình thoát bất thường, cửa sổ vẫn mở và hiển thị lỗi của video đó. Lịch sử lưu đường dẫn thư mục kết quả. Phụ đề và video đã xuất xong được giữ lại.

Nếu không thấy tiến độ mới, dữ liệu đầu ra tăng hoặc bộ đếm tải/tách nhạc tăng trong 15 phút, DoRa dừng video đó và chuyển sang video tiếp theo. Với máy chậm hoặc lần đầu tải mô hình lớn, có thể đặt biến môi trường `DORA_IDLE_TIMEOUT` thành số giây dương trước khi mở DoRa. Ví dụ, `1800` tương ứng với 30 phút. Một bước dài không phát tín hiệu tiến độ cũng có thể bị dừng.

Trong lúc chạy, cửa sổ hiển thị phần nhật ký gần nhất và gộp các cập nhật tiến độ liên tiếp để nút **Dừng** vẫn phản hồi. Nếu lịch sử đang được ghi và báo bận, hãy mở lại sau vài giây.

Trước khi trích âm thanh, DoRa kiểm tra giới hạn WAV 32-bit và chỗ trống tối thiểu cho các tệp âm thanh. Phép tính này chưa gồm MP4, tệp tách nhạc tạm và mô hình tải lần đầu. Nếu video vượt giới hạn WAV, hãy kiểm tra thời lượng trong tệp nguồn hoặc chia video thành các phần ngắn hơn.

Khi cần chẩn đoán, mở **Lịch sử** và chọn thư mục của video lỗi. Xem `error.log`, phần cuối `worker.log` và `progress.jsonl`. Nếu bản cài EXE đóng cả cửa sổ, xem `%LOCALAPPDATA%\DoRaStudio\startup.log`. Che URL riêng tư và đường dẫn cá nhân trước khi chia sẻ nhật ký.

## 6. AI và cấu hình

- Faster Whisper `small`, CPU int8; MarianMT `Helsinki-NLP/opus-mt-zh-vi`, CPU; Piper tiếng Việt trên CPU; Demucs `htdemucs`, CPU. Ở chế độ MarianMT, bản dịch và giọng đọc đều được tạo trên máy, không cần API key. Khi chọn Gemini hoặc Groq/OpenAI, DoRa gửi văn bản cần dịch cho dịch vụ bạn chọn. Giọng Piper vẫn được tạo trên máy. Mô hình tải lần đầu từ Hugging Face và kho trọng số Demucs; từ đó xử lý video local dựa trên cache. Tải URL và tải/cập nhật model vẫn cần Internet. Không cần GPU, nhưng có thể chậm. Khuyến nghị 16 GB RAM, SSD, 10–20 GB trống cho runtime/cache/video ngắn; video dài cần nhiều hơn. Đây là ước tính, không phải benchmark.
- MarianMT dịch từng đoạn, chưa có hiểu ngữ cảnh xuyên video như LLM, đôi khi sai tên riêng hoặc thuật ngữ. Giọng Piper không clone người nói; có thể phát âm chưa chuẩn. Hệ thống tăng tốc đoạn đọc dài để vừa mốc thời gian; nếu quá 1.6x có cảnh báo. Demucs có thể còn sót tiếng Trung hoặc mất hiệu ứng. Không có tự nhận diện phụ đề Trung dính cứng hay tự kiểm định bản dịch.
- Demucs 4.0.1 dùng checkpoint cũ nên subprocess chỉ tải checkpoint chính thức với `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`; không nhập checkpoint tùy ý. Chỉ dùng model từ nguồn đáng tin cậy.
- Chỉ xử lý nội dung có quyền sử dụng. Giấy phép component/model xem THIRD_PARTY.md. Nếu phân phối installer, cần rà soát nghĩa vụ GPL/attribution và mã nguồn tương ứng.

## 7. Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Đặt `DORA_TEST_TK=1` để chạy cả kiểm tra giao diện trên máy có Tk. Workflow [Verify Vietnamese voices on Windows](.github/workflows/verify-voices.yml) kiểm tra 67 người đọc, dựng MP4 và SRT từ bộ nhớ đệm, rồi chạy trọn quy trình với video tiếng Trung tạo bằng Piper. Bộ kiểm thử dùng thiết bị âm thanh giả lập cho nút nghe thử. Hãy nghe trên loa thực tế để đánh giá chất lượng và phát âm.
