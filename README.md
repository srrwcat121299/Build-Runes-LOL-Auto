# lolrunes-cli

Tool tự động áp ngọc bổ trợ League of Legends theo recommendation từ League Client.

Có hai chế độ:

- CLI/debug: chạy trong console, dễ xem log chi tiết.
- Tray app/exe: chạy nền ở system tray, không hiện taskbar khi ẩn; chỉ hiện cửa sổ khi người dùng bấm `Show`.

## Build EXE

Cài build dependencies và đóng gói:

```powershell
.\build-exe.bat
```

File output:

```text
dist\LOLRunesAuto.exe
```

Bạn có thể add shortcut của `dist\LOLRunesAuto.exe` vào `shell:startup`.

Build dùng wrapper `lolrunes_tray.py` để giữ package context đúng khi đóng gói. Không build trực tiếp `lolrunes\tray.py`, vì khi đó relative imports trong package có thể lỗi.

Tray app sẽ:

- Khởi động ẩn ở system tray.
- Chờ League Client.
- Khi phát hiện League Client hoặc champ select, vẫn tiếp tục chạy ẩn trong tray cho tới khi người dùng bấm `Show`.
- Khi vào champ select, tự bind tối đa 7 rune profile vào các trang ngọc editable hiện có.
- Tên trang ngọc có dạng `Tướng-Keystone`, lấy 2 từ đầu của keystone, ví dụ `Zed-Thu thập`, `Zed-Quyền năng`.
- Cùng lúc đó, tool cũng tự áp 2 phép bổ trợ (summoner spells) có tỉ lệ chọn cao nhất theo tướng + chế độ chơi hiện tại.
- Khi có gợi ý trang bị cho tướng vừa chọn, ứng dụng gửi URL sang PhoneBox. Bạn vẫn có thể bấm biểu tượng tray đang nhấp nháy để mở link trên Windows.
- Đóng cửa sổ sẽ chỉ hide về tray; muốn thoát hẳn dùng menu tray `Exit` hoặc nút `Exit`.

## Chạy CLI Debug

```powershell
python -m lolrunes.cli watch
```

Chạy một vòng kiểm tra:

```powershell
python -m lolrunes.cli watch --once
```

Lệnh thủ công:

```powershell
python -m lolrunes.cli recommend Zed --mode aram
python -m lolrunes.cli show Ahri --mode classic
python -m lolrunes.cli apply Zed --mode aram --pick 2
```

## Hành Vi

- Luôn ưu tiên lấy rune profiles từ League Client API.
- Online thành công thì lưu cache JSON local.
- Online lỗi hoặc không có dữ liệu thì fallback cache local.
- Không tạo rune page mới trong flow bình thường; tool chỉ ghi đè các page editable hiện có.
- Khi bind nhiều profile, tool ưu tiên page đã có prefix `Tướng-`, sau đó dùng các custom page editable cũ nhất.
- Auto mode không yêu cầu chọn role. Nếu client không trả lane/vị trí, tool dùng `NONE`.

Khi có nhiều profile, tool cố gắng lấp đầy tối đa 7 rune pages. Thứ tự page `1` đến `7` giữ theo thứ tự recommendation League Client trả về, xem như thứ tự phổ biến:

1. Ưu tiên các profile có keystone khác nhau.
2. Nếu chưa đủ 7, cho phép lặp keystone nhưng ưu tiên secondary tree khác nhau.
3. Nếu vẫn chưa đủ 7, lấy thêm các profile còn lại có bộ rune khác nhau.
4. Nếu League Client chỉ trả ít profile, tool sẽ lặp lại profile tốt nhất để vẫn ghi đủ 7 trang ngọc.

```text
Available profiles
  1. Electrocute | Domination + Sorcery
  2. Conqueror | Precision + Resolve
  3. Dark Harvest | Domination + Precision
```

## Local Cache

Rune profiles được lưu dạng JSON, mỗi profile một file:

```text
%USERPROFILE%\.lolrunes\profiles\champion-238\map-12\position-NONE\01.json
%USERPROFILE%\.lolrunes\profiles\champion-238\map-12\position-NONE\02.json
```

Index file (`01.json`, `02.json`, ...) là thứ tự profile dùng khi bind vào rune pages.

Kết quả spell (xem bên dưới) cũng được cache tương tự tại `%USERPROFILE%\.lolrunes\spells\champion-{id}\map-{id}\position-{role}\spells.json`.

## Phép Bổ Trợ (Summoner Spells)

Cùng lúc bind rune, tool tự động fetch cặp phép bổ trợ có tỉ lệ chọn (pick rate) cao nhất theo tướng + vị trí + chế độ chơi, rồi áp thẳng vào lựa chọn hiện tại trong champ select.

- League Client (LCU) không có endpoint gợi ý phép bổ trợ như rune, và CommunityDragon cũng không có dữ liệu này. Tool lấy dữ liệu từ trang build công khai của **op.gg** (không cần đăng nhập/API key) — đây là scraping HTML không chính thức, có thể lỗi bất cứ lúc nào nếu op.gg đổi cấu trúc trang.
- Online fetch thất bại (mạng lỗi, op.gg đổi layout, ...) thì fallback về cache local giống flow rune; nếu chưa từng cache thành công lần nào, tool bỏ qua bước áp spell và chỉ log cảnh báo, không ảnh hưởng tới việc bind rune.
- Chế độ **Arena** hiện op.gg không có bảng thống kê spell riêng, nên tính năng này sẽ luôn bỏ qua (log cảnh báo) khi chơi Arena.
- Ô 1 (phím `D` mặc định) và ô 2 (phím `F` mặc định): tool luôn xếp **Flash vào ô 2 (F)**, phép còn lại vào ô 1 (D), bất kể thứ tự op.gg hiển thị.

## Gợi Ý Trang Bị (Item Build)

Khi khoá tướng, tool tính sẵn link trang build op.gg tương ứng (tướng + vị trí + chế độ chơi) nhưng **không tự mở trình duyệt**:

- Ở chế độ CLI/watch: link được in ra log console.
- Ở tray app: gửi dữ liệu đến `POST http://127.0.0.1:8765/api/push/lol-build-card` và chuyển PhoneBox sang trang có ID `gaming`. Widget Custom HTML trên trang đó hiển thị thứ tự kỹ năng, trang bị và các tỷ lệ từ OP.GG. Dữ liệu được giữ trong trận và dọn khi về sảnh. Click biểu tượng tray vẫn mở link trong trình duyệt mặc định của Windows.

## FPS trên PhoneBox

Khi RTSS theo dõi `League of Legends.exe`, tray app đọc bộ nhớ chia sẻ ở chế độ chỉ đọc và gửi số liệu qua `POST /api/push/lol-fps`. Average, Realtime, Min, Max và 0,1% low lấy từ các trường FPS do RTSS xuất. Các chỉ số thống kê chỉ xuất hiện khi RTSS có phiên thống kê với số mẫu hợp lệ. Biểu đồ dùng mẫu frametime trực tiếp từ RTSS.

## Nguồn Dữ Liệu

- Champion, rune, rune style, summoner spell names: CommunityDragon latest game data.
- Rune recommendation và thao tác rune page: League Client Update API local qua `lockfile`.
- Summoner spell recommendation (cặp spell pick rate cao nhất) và link gợi ý trang bị: scrape trang build công khai của op.gg.

## Development

Cài local:

```powershell
python -m pip install -e .
```

Test:

```powershell
python -m unittest discover -s tests
python -m compileall lolrunes tests
```
