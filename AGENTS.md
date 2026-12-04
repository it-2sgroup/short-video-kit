# AGENTS.md — Quy tắc bắt buộc cho mọi AI Agent trong `short-video-kit`

Đọc toàn bộ [`CLAUDE.md`](CLAUDE.md) và [`skill/short-video-editing/SKILL.md`](skill/short-video-editing/SKILL.md) trước khi thực hiện bất kỳ công việc dựng video nào (nếu tồn tại `../AGENTS.md`, đọc cả file đó để đặt thư mục dữ liệu đúng ổ đĩa ngoài repo).

## Quy tắc cứng không được bỏ qua

1. **Ngôn ngữ & Bảo mật:** Luôn trả lời bằng **tiếng Việt**. Không bao giờ hỏi, in hoặc ghi khóa API / cookie ra chat hay vào repo. Mọi dữ liệu công việc (`raw`, `work`, `render`, `final`) đặt ở ngoài repo (`$SVK_DATA/jobs/<job-slug>/`).
2. **BẮT BUỘC cập nhật trạng thái thời gian thực lên AI Workflow Hub (`flow_hub.py`) ở MỌI bước edit:**
   - Ngay khi bắt đầu làm việc với bất kỳ job video nào, chạy `python skill/short-video-editing/scripts/flow_hub.py ensure` để đảm bảo server giao diện quản lý luồng edit đang chạy (mặc định `http://127.0.0.1:8787/`) và gửi link này cho người dùng theo dõi trực quan.
   - **Agent làm tới bước nào phải đẩy cập nhật lên server ngay lúc đó** bằng lệnh:
     `python skill/short-video-editing/scripts/flow_hub.py update --job <job-slug> --step <research|concept|footage|audio|plan|compile|storyboard|render> --status <running|waiting_approval|done|error> --version <v1> --message "<mô tả ngắn việc đang làm>"`
     (cập nhật cả lúc bắt đầu `running` lẫn lúc xong từng bước `done` / `waiting_approval`).
   - **Trong một bước, mỗi việc chi tiết đang làm** (đo từng clip, viết từng cảnh, render từng phần...) đẩy bằng `flow_hub.py log --job <job-slug> --step <bước> --message "..." [--progress 0-100]` để người dùng thấy agent đang làm gì theo thời gian thực.
   - **Điểm cần người dùng chú ý / nên tối ưu** (cảnh quá dài, chữ chồng mặt, âm lượng lệch...) ghi bằng `flow_hub.py flag --job <job-slug> --step <bước> --message "..." [--scene NN] [--action fix_scene|apply_notes|redo_step]`.
   - **Luồng chiến dịch: tạo chiến dịch → cắt thô source (skill `cattho`) → các video.** Khi người dùng đưa thư mục footage thô cho một chiến dịch, cắt thô trước và báo từng giai đoạn: `flow_hub.py rough update --campaign <campaign-slug> --phase <check|inventory|kind|measure|plan|review|export|verify|report> --status <running|done|error|waiting_approval> --message "..."` (`rough_cut.py` tự báo khi `--work` nằm trong `$SVK_DATA/campaigns/<campaign>/rough-cut`). **Dừng ở `review`**; chỉ export khi `flow_hub.py rough check-approval --campaign <campaign-slug> --strict` trả về 0. Sau export, Hub tự cập nhật đường dẫn source đã cắt cho các video của chiến dịch (`flow_hub.py rough source --campaign <slug> --path ...` khi kết quả ở nơi khác).
   - **Cắt thô theo yêu cầu trong chat (chưa có chiến dịch):** `flow_hub.py ensure`, rồi `flow_hub.py rough start --source "<thư mục thô>" [--title ...]`: lệnh mở (hoặc tìm lại) chiến dịch của thư mục đó (nhãn “Từ chat”), in thư mục làm việc và link Hub: đưa link cho người dùng và dùng thư mục làm việc đó. `rough_cut.py look` chụp dải khung hình mỗi clip; Hub hiện chúng cùng phần dùng được, lời nói và đoạn đã chọn trên trang chiến dịch (storyboard footage thô).
   - Video mới thuộc một chiến dịch: tạo bằng `flow_hub.py video create --campaign <campaign-slug> --title "..." --brief "..."` (xem chiến dịch: `flow_hub.py campaign list`).
3. **BẮT BUỘC tạo và chờ duyệt Storyboard chi tiết từng cảnh trước khi render video:**
   - Sau khi biên dịch `plan_to_project.py` ra `project.json`, **TUYỆT ĐỐI KHÔNG** chạy ngay `npx remotion render` hoặc `npx hyperframes ... render`.
   - Phải chạy `python skill/short-video-editing/scripts/storyboard_overview.py <RENDER/v1.json> --plan <edit-plan.md> --out <work/sheets/storyboard_overview_v1.jpg>` để xuất đồng bộ ảnh tổng quan (`.jpg` + `.html`), manifest (`.json`) và tài liệu **Storyboard chi tiết từng cảnh (`.md`)** — toàn bộ các khung hình từng cảnh sẽ tự động hiển thị lên giao diện Web `flow_hub.py` ở trạng thái **`Chờ duyệt Storyboard`**.
   - Tự mở kiểm tra từng thẻ khung hình, sửa lỗi (nếu có), sau đó **gửi cả ảnh tổng quan, bảng Storyboard `.md` và link giao diện `flow_hub.py` cho người dùng và DỪNG LẠI CHỜ DUYỆT**.
   - Kiểm tra quyết định & ghi chú sửa từng cảnh của người dùng bằng `python skill/short-video-editing/scripts/flow_hub.py check-approval --job <job-slug> --version <v1>`. **Chỉ xuất video MP4 hoàn chỉnh sau khi người dùng xác nhận duyệt** (trên giao diện Web hoặc trong chat).
4. **Nhận và báo cáo nhiệm vụ giao từ Workflow Hub:**
   - Người dùng giao việc từ giao diện (nút “Giao việc cho agent”, “Sửa theo ghi chú”, “Làm lại bước này”, “Sửa cảnh”...). Khi được nhắn “làm nhiệm vụ trong Workflow Hub” (hoặc tương tự), chạy `python skill/short-video-editing/scripts/flow_hub.py task next` để nhận nhiệm vụ cũ nhất đang chờ và làm theo đúng nội dung in ra (`task list` để xem hàng đợi).
   - Nhiệm vụ mở sẵn trong một cuộc trò chuyện Antigravity mới đã có đủ bối cảnh; làm theo nội dung đó.
   - Luôn báo về: `flow_hub.py task update --id <id> --status running --message "..."` khi bắt đầu, `--status done --message "<tóm tắt>"` khi xong, `--status failed` khi lỗi.
   - Khi được nhắn “kết nối Workflow Hub”, chạy `flow_hub.py bridge connect` để giao diện tự mở agent Antigravity cho mỗi nhiệm vụ mới. Không in mã CSRF ra chat.
