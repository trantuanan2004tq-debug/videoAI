# Thành phần bên thứ ba và giấy phép

DoRa gọi các thư viện/mô hình sau. Gói mã nguồn này không chứa trọng số mô hình hay binary của bên thứ ba. Bộ cài tự build tải các thư viện từ các nhà phát hành; metadata và file license đi kèm các wheel được giữ nguyên. Nếu phân phối installer cho người khác, cần rà soát giấy phép và thực hiện đầy đủ nghĩa vụ cung cấp mã nguồn tương ứng/attribution (đặc biệt với FFmpeg GPL, Piper GPL, PyInstaller và các thư viện native). Không coi tài liệu này là thay thế các nghĩa vụ đó.

- CPython — https://www.python.org/psf/license/
- PyInstaller — https://github.com/pyinstaller/pyinstaller (GPL kèm ngoại lệ bootloader)
- Inno Setup — https://jrsoftware.org/isinfo.php
- FFmpeg/Gyan essentials (libx264 GPL) — https://ffmpeg.org/legal.html ; https://www.gyan.dev/ffmpeg/builds/ ; https://github.com/GyanD/codexffmpeg
- Faster Whisper — https://github.com/SYSTRAN/faster-whisper (MIT); Whisper models — https://github.com/openai/whisper
- MarianMT Chinese–Vietnamese — https://huggingface.co/Helsinki-NLP/opus-mt-zh-vi (Apache-2.0)
- Transformers — https://github.com/huggingface/transformers (Apache-2.0)
- Piper — https://github.com/OHF-Voice/piper1-gpl (GPL-3.0)
- [Danh mục Piper](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/voices.json) cung cấp thông tin về các mô hình sau. Mỗi liên kết dẫn đến thẻ của đúng phiên bản đã chọn.
  - [VAIS 1000](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/vi/vi_VN/vais1000/medium/MODEL_CARD) sử dụng [VAIS-1000 Vietnamese Speech Synthesis Corpus](https://ieee-dataport.org/documents/vais-1000-vietnamese-speech-synthesis-corpus) theo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Giọng cơ sở là Cori Samuel, Hi-Fi TTS reader 92.
  - [25 Hours](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/vi/vi_VN/25hours_single/low/MODEL_CARD) sử dụng InfoRe Technology 1. Thẻ mô hình ghi chưa rõ giấy phép dữ liệu. Giọng cơ sở là Ryan.
  - [VIVOS](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/vi/vi_VN/vivos/x_low/MODEL_CARD) dẫn tới [bộ dữ liệu VIVOS](https://ailab.hcmus.edu.vn/vivos/) và ghi [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
  - [Huayan](https://huggingface.co/rhasspy/piper-voices/blob/e929968c3761f1c281875787685a745863db838d/zh/zh_CN/huayan/medium/MODEL_CARD) dùng để tạo đoạn tiếng Trung tổng hợp trong bài kiểm thử trên GitHub.
  - Các ghi chú trên mô tả dữ liệu huấn luyện. Cần kiểm tra quyền sử dụng mô hình và âm thanh đầu ra cho mục đích cụ thể.
- Demucs — https://github.com/facebookresearch/demucs (MIT; check model terms)
- PyTorch / torchaudio — https://pytorch.org/
- VieNeu-TTS (v3 Turbo / v3 Nano offline Vietnamese TTS & instant voice cloning) — https://github.com/pnnbao97/VieNeu-TTS (Apache-2.0); along with ONNX Runtime (MIT), sea-g2p, soxr (LGPL-2.1), and kaldi-native-fbank (Apache-2.0)
- yt-dlp — https://github.com/yt-dlp/yt-dlp (Unlicense for source; packaged components may differ)
- pywebview — https://github.com/r0x0r/pywebview (BSD-3-Clause); renders via the system Microsoft Edge WebView2 Runtime on Windows 10/11
