# AGENTS.md — Quy tắc bắt buộc cho mọi AI Agent trong `short-video-kit`

Đọc toàn bộ [`CLAUDE.md`](CLAUDE.md) và [`skill/short-video-editing/SKILL.md`](skill/short-video-editing/SKILL.md) trước khi thực hiện bất kỳ công việc dựng video nào (nếu tồn tại `../AGENTS.md`, đọc cả file đó để đặt thư mục dữ liệu đúng ổ đĩa ngoài repo).

## Quy tắc cứng không được bỏ qua

1. **Ngôn ngữ & Bảo mật:** Luôn trả lời bằng **tiếng Việt**. Không bao giờ hỏi, in hoặc ghi khóa API / cookie ra chat hay vào repo. Mọi dữ liệu công việc (`raw`, `work`, `render`, `final`) đặt ở ngoài repo (`$SVK_DATA/jobs/<job-slug>/`).
2. **BẮT BUỘC tạo và chờ duyệt Storyboard chi tiết từng cảnh trước khi render video:**
   - Sau khi biên dịch `plan_to_project.py` ra `project.json`, **TUYỆT ĐỐI KHÔNG** chạy ngay `npx remotion render` hoặc `npx hyperframes ... render`.
   - Phải chạy `python skill/short-video-editing/scripts/storyboard_overview.py <RENDER/v1.json> --plan <edit-plan.md> --out <work/sheets/storyboard_overview.jpg>` để xuất đồng bộ:
     - **Ảnh tổng quan toàn cảnh (`storyboard_overview.jpg` + `.html`)** chứa toàn bộ khung hình 9:16 thực tế đã vào form chữ, màu phim và phụ đề;
     - **Tài liệu Storyboard chi tiết từng cảnh (`storyboard_overview.md`)** liệt kê đầy đủ cho từng cảnh `#01..#N`: thời gian, nhịp (`HOOK`/`STEP`/`RESULT`/`CTA`), file gốc (`@In`), góc máy & chuyển cảnh, mô tả cảnh quay, preset hiệu ứng + nội dung chữ trên màn hình, và câu lời thoại tương ứng.
   - Tự mở kiểm tra từng thẻ khung hình, sửa lỗi (nếu có), sau đó **gửi cả ảnh tổng quan (`.jpg`/`.html`) lẫn bảng Storyboard chi tiết từng cảnh (`.md`) cho người dùng và DỪNG LẠI CHỜ DUYỆT**.
   - **Chỉ xuất video MP4 hoàn chỉnh sau khi người dùng xác nhận duyệt** (trừ khi ngay trong câu lệnh người dùng nói rõ *"render xuất luôn không cần chờ duyệt"*).
