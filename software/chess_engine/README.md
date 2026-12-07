# Module Chess Engine (`software/chess_engine/`)

Đóng gói giao tiếp với các AI Cờ tướng (UCI / UCCI) và kiểm tra tính hợp lệ của nước đi người chơi từ camera.

## Thành phần (`engines.py`)

- **`PikafishEngine`**: Giao tiếp `pikafish.exe` qua chuẩn UCI, hỗ trợ điều chỉnh `UCI_LimitStrength`, `UCI_Elo` (`400–3000`), `Skill Level`, `Threads`, `Hash`.
- **`EleeyeEngine`**: Giao tiếp `eleeye.exe` qua chuẩn UCCI (chế độ Medium).
- **`WukongEngine`**: Chạy `wukong-xiangqi-main/.../uci.js` qua Node.js (chế độ Easy).
- **Kiểm tra luật & chuyển đổi FEN**:
  - `ucci_to_grid_label`: Chuyển nước đi UCCI (`h2e2`) sang nhãn lưới dự án (`H8` → `E8`, có xét `BOARD_FLIP_X` / `BOARD_FLIP_Y`).
  - `validate_opponent_transition`: Kiểm tra sự thay đổi trạng thái bàn cờ giữa trước và sau nước đi của người chơi so với tập nước hợp lệ.
  - `apply_ucci_move_to_fen_board`: Cập nhật FEN dự kiến sau nước đi của robot.
