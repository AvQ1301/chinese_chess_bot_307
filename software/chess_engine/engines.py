"""UCI/UCCI Chinese Chess engine integrations (Pikafish, Wukong, Eleeye) and move validation."""

import subprocess
from config import BOARD_FLIP_X, BOARD_FLIP_Y, ROW_LABELS


class PikafishEngine:
    def __init__(self, engine_path="pikafish.exe", threads=4, hash_mb=256, elo=None, skill_level=None, limit_strength=None):
        self.engine_path = engine_path
        self.threads = max(1, int(threads))
        self.hash_mb = max(16, int(hash_mb))
        self.elo = None if elo is None else int(elo)
        self.skill_level = None if skill_level is None else int(skill_level)
        self.limit_strength = limit_strength
        self.engine = None

    def _send_option(self, name, value):
        if self.engine is None:
            return
        self.engine.stdin.write(f"setoption name {name} value {value}\n")

    def _apply_strength_options(self):
        if self.engine is None:
            return

        limit = self.limit_strength
        if limit is None:
            limit = (self.elo is not None and self.elo > 0) or (self.skill_level is not None and self.skill_level >= 0)

        self._send_option("UCI_LimitStrength", "true" if limit else "false")
        if limit and self.elo is not None and self.elo > 0:
            self._send_option("UCI_Elo", int(self.elo))
        if limit and self.skill_level is not None and self.skill_level >= 0:
            self._send_option("Skill Level", int(self.skill_level))

    def set_strength(self, elo=None, skill_level=None, limit_strength=None):
        if elo is not None:
            self.elo = int(elo)
        if skill_level is not None:
            self.skill_level = int(skill_level)
        if limit_strength is not None:
            self.limit_strength = bool(limit_strength)

        if self.engine is not None:
            self._apply_strength_options()
            self.engine.stdin.write("isready\n")
            self.engine.stdin.flush()

    def start(self):
        self.engine = subprocess.Popen(
            self.engine_path,
            universal_newlines=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Keep engine options configurable, but avoid ucinewgame/reset each turn
        # so behavior stays close to legacy code_all flow.
        self.engine.stdin.write("uci\n")
        self.engine.stdin.write(f"setoption name Threads value {self.threads}\n")
        self.engine.stdin.write(f"setoption name Hash value {self.hash_mb}\n")
        self._apply_strength_options()
        self.engine.stdin.write("isready\n")
        self.engine.stdin.flush()

    def stop(self):
        if self.engine is None:
            return
        try:
            self.engine.stdin.write("quit\n")
            self.engine.stdin.flush()
        except Exception:
            pass

    def get_best_move(self, fen_string, think_time_ms, keep_alive_cb=None, timeout_sec=None, start_fen=None, move_history=None):
        if self.engine is None:
            return None, " LỖI: Engine chưa được khởi tạo."
            
        if start_fen and move_history is not None:
            moves_str = " ".join(move_history)
            self.engine.stdin.write(f"position fen {start_fen} moves {moves_str}\n")
        else:
            self.engine.stdin.write(f"position fen {fen_string}\n")
        self.engine.stdin.write(f"go movetime {think_time_ms}\n")
        self.engine.stdin.flush()

        # Keep compatibility with UI callback in caller while waiting for bestmove.
        if keep_alive_cb:
            keep_alive_cb()

        game_over_msg = None
        while True:
            line = self.engine.stdout.readline().strip()
            if keep_alive_cb:
                keep_alive_cb()

            if not line:
                if self.engine.poll() is not None:
                    return None, " LỖI: Pikafish đã thoát khi đang tính nước đi."
                continue

            parts = line.split()

            if "score" in parts and "mate" in parts:
                mate_idx = parts.index("mate")
                if mate_idx + 1 < len(parts):
                    mate_val = parts[mate_idx + 1]
                    if mate_val == "1":
                        game_over_msg = " CHIẾU TƯỚNG HẾT CỜ! NƯỚC ĐI NÀY SẼ KẾT LIỄU BẠN (MÁY THẮNG)!"
                    elif mate_val in ("-1", "0"):
                        game_over_msg = " MÁY TÍNH ĐANG BỊ CHIẾU BÍ VÀ SẮP THUA!"

            if line.startswith("bestmove"):
                best_move = parts[1] if len(parts) > 1 else ""
                if best_move in ("(none)", "0000"):
                    return None, " CHÚC MỪNG! BẠN ĐÃ CHIẾU BÍ VÀ GIÀNH CHIẾN THẮNG TRƯỚC AI!"
                return best_move, game_over_msg


def ucci_to_grid_label(ucci_str):
    file_char = ucci_str[0].lower()
    rank_char = ucci_str[1]
    col_idx = ord(file_char) - ord("a")
    row_idx = 9 - int(rank_char)

    if row_idx < 0 or row_idx >= len(ROW_LABELS):
        raise ValueError("Tọa độ UCCI không hợp lệ")
    if col_idx < 0 or col_idx >= 9:
        raise ValueError("Tọa độ UCCI không hợp lệ")
    row = ROW_LABELS[row_idx]
    return f"{row}{col_idx + 1}"


def _parse_fen(fen_string):
    parts = fen_string.strip().split()
    if not parts:
        raise ValueError("FEN rỗng")

    board_part = parts[0]
    side_part = parts[1] if len(parts) > 1 else "w"
    rest_parts = parts[2:] if len(parts) > 2 else []

    rows = board_part.split("/")
    if len(rows) != 10:
        raise ValueError("FEN không có đủ 10 hàng")

    board = []
    for row in rows:
        parsed_row = []
        for ch in row:
            if ch.isdigit():
                parsed_row.extend(["."] * int(ch))
            else:
                parsed_row.append(ch)
        if len(parsed_row) != 9:
            raise ValueError("FEN không có đủ 9 cột")
        board.append(parsed_row)

    return board, side_part, rest_parts


def _board_to_fen_board_part(board):
    row_strings = []
    for row in board:
        out = []
        empty_count = 0
        for cell in row:
            if cell == ".":
                empty_count += 1
            else:
                if empty_count:
                    out.append(str(empty_count))
                    empty_count = 0
                out.append(cell)
        if empty_count:
            out.append(str(empty_count))
        row_strings.append("".join(out))
    return "/".join(row_strings)


def _to_ucci(x, y):
    return f"{chr(ord('a') + x)}{9 - y}"


def _ucci_to_xy(ucci_pos):
    if len(ucci_pos) != 2:
        raise ValueError("Tọa độ UCCI không hợp lệ")
    file_char = ucci_pos[0].lower()
    rank_char = ucci_pos[1]
    if not ("a" <= file_char <= "i") or not rank_char.isdigit():
        raise ValueError("Tọa độ UCCI không hợp lệ")

    x = ord(file_char) - ord("a")
    rank = int(rank_char)
    if rank < 0 or rank > 9:
        raise ValueError("Rank UCCI phải từ 0..9")
    y = 9 - rank
    return x, y


def _in_bounds(x, y):
    return 0 <= x < 9 and 0 <= y < 10


def _piece_side(piece):
    if piece == ".":
        return None
    return "w" if piece.isupper() else "b"


def _is_enemy(piece_a, piece_b):
    sa = _piece_side(piece_a)
    sb = _piece_side(piece_b)
    return sa is not None and sb is not None and sa != sb


def _is_friend(piece_a, piece_b):
    sa = _piece_side(piece_a)
    sb = _piece_side(piece_b)
    return sa is not None and sb is not None and sa == sb


def _palace_contains(side, x, y):
    if side == "b":
        return 3 <= x <= 5 and 0 <= y <= 2
    return 3 <= x <= 5 and 7 <= y <= 9


def _find_king(board, side):
    king = "K" if side == "w" else "k"
    for y in range(10):
        for x in range(9):
            if board[y][x] == king:
                return x, y
    return None


def _kings_face_each_other(board):
    wk = _find_king(board, "w")
    bk = _find_king(board, "b")
    if wk is None or bk is None:
        return False
    if wk[0] != bk[0]:
        return False

    x = wk[0]
    y1, y2 = sorted([wk[1], bk[1]])
    for y in range(y1 + 1, y2):
        if board[y][x] != ".":
            return False
    return True


def _apply_move(board, move):
    fx, fy, tx, ty = move
    new_board = [row[:] for row in board]
    piece = new_board[fy][fx]
    new_board[fy][fx] = "."
    new_board[ty][tx] = piece
    return new_board


def _gen_rook_like(board, x, y, side, is_cannon=False):
    moves = []
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]

    for dx, dy in dirs:
        cx, cy = x + dx, y + dy
        seen_screen = False

        while _in_bounds(cx, cy):
            target = board[cy][cx]

            if not is_cannon:
                if target == ".":
                    moves.append((x, y, cx, cy))
                else:
                    if _piece_side(target) != side:
                        moves.append((x, y, cx, cy))
                    break
            else:
                if not seen_screen:
                    if target == ".":
                        moves.append((x, y, cx, cy))
                    else:
                        seen_screen = True
                else:
                    if target != ".":
                        if _piece_side(target) != side:
                            moves.append((x, y, cx, cy))
                        break

            cx += dx
            cy += dy

    return moves


def _gen_horse(board, x, y, side):
    moves = []
    steps = [
        (1, 2, 0, 1),
        (-1, 2, 0, 1),
        (1, -2, 0, -1),
        (-1, -2, 0, -1),
        (2, 1, 1, 0),
        (2, -1, 1, 0),
        (-2, 1, -1, 0),
        (-2, -1, -1, 0),
    ]

    for dx, dy, lx, ly in steps:
        leg_x, leg_y = x + lx, y + ly
        tx, ty = x + dx, y + dy
        if not _in_bounds(tx, ty) or not _in_bounds(leg_x, leg_y):
            continue
        if board[leg_y][leg_x] != ".":
            continue

        target = board[ty][tx]
        if target == "." or _piece_side(target) != side:
            moves.append((x, y, tx, ty))

    return moves


def _gen_elephant(board, x, y, side):
    moves = []
    for dx, dy in [(2, 2), (2, -2), (-2, 2), (-2, -2)]:
        eye_x, eye_y = x + dx // 2, y + dy // 2
        tx, ty = x + dx, y + dy
        if not _in_bounds(tx, ty):
            continue

        if side == "w" and ty < 5:
            continue
        if side == "b" and ty > 4:
            continue

        if board[eye_y][eye_x] != ".":
            continue

        target = board[ty][tx]
        if target == "." or _piece_side(target) != side:
            moves.append((x, y, tx, ty))

    return moves


def _gen_advisor(board, x, y, side):
    moves = []
    for dx, dy in [(1, 1), (1, -1), (-1, 1), (-1, -1)]:
        tx, ty = x + dx, y + dy
        if not _in_bounds(tx, ty):
            continue
        if not _palace_contains(side, tx, ty):
            continue
        target = board[ty][tx]
        if target == "." or _piece_side(target) != side:
            moves.append((x, y, tx, ty))
    return moves


def _gen_king(board, x, y, side):
    moves = []
    for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        tx, ty = x + dx, y + dy
        if not _in_bounds(tx, ty):
            continue
        if not _palace_contains(side, tx, ty):
            continue
        target = board[ty][tx]
        if target == "." or _piece_side(target) != side:
            moves.append((x, y, tx, ty))
    return moves


def _gen_pawn(board, x, y, side):
    moves = []
    if side == "w":
        deltas = [(0, -1)]
        crossed = y <= 4
    else:
        deltas = [(0, 1)]
        crossed = y >= 5

    if crossed:
        deltas.extend([(1, 0), (-1, 0)])

    for dx, dy in deltas:
        tx, ty = x + dx, y + dy
        if not _in_bounds(tx, ty):
            continue
        target = board[ty][tx]
        if target == "." or _piece_side(target) != side:
            moves.append((x, y, tx, ty))
    return moves


def _gen_pseudo_moves(board, side):
    moves = []
    for y in range(10):
        for x in range(9):
            piece = board[y][x]
            if piece == "." or _piece_side(piece) != side:
                continue

            p = piece.lower()
            if p == "r":
                moves.extend(_gen_rook_like(board, x, y, side, is_cannon=False))
            elif p == "c":
                moves.extend(_gen_rook_like(board, x, y, side, is_cannon=True))
            elif p == "n":
                moves.extend(_gen_horse(board, x, y, side))
            elif p == "b":
                moves.extend(_gen_elephant(board, x, y, side))
            elif p == "a":
                moves.extend(_gen_advisor(board, x, y, side))
            elif p == "k":
                moves.extend(_gen_king(board, x, y, side))
            elif p == "p":
                moves.extend(_gen_pawn(board, x, y, side))
    return moves


def _is_square_attacked(board, tx, ty, attacker_side):
    for move in _gen_pseudo_moves(board, attacker_side):
        _, _, mx, my = move
        if mx == tx and my == ty:
            return True
    return False


def _is_in_check(board, side):
    king_pos = _find_king(board, side)
    if king_pos is None:
        return True

    enemy = "b" if side == "w" else "w"
    if _is_square_attacked(board, king_pos[0], king_pos[1], enemy):
        return True

    return _kings_face_each_other(board)


def _gen_legal_moves(board, side):
    legal = []
    for move in _gen_pseudo_moves(board, side):
        next_board = _apply_move(board, move)
        if _kings_face_each_other(next_board):
            continue
        if _is_in_check(next_board, side):
            continue
        legal.append(move)
    return legal


def _board_equals(b1, b2):
    for y in range(10):
        for x in range(9):
            if b1[y][x] != b2[y][x]:
                return False
    return True


def _piece_name_vi(piece):
    names = {
        "k": "Tướng",
        "a": "Sĩ",
        "b": "Tượng",
        "n": "Mã",
        "r": "Xe",
        "c": "Pháo",
        "p": "Tốt",
    }
    return names.get(piece.lower(), "Quân")


def _count_between_straight(board, fx, fy, tx, ty):
    if fx != tx and fy != ty:
        return None

    blockers = 0
    if fx == tx:
        step = 1 if ty > fy else -1
        for y in range(fy + step, ty, step):
            if board[y][fx] != ".":
                blockers += 1
    else:
        step = 1 if tx > fx else -1
        for x in range(fx + step, tx, step):
            if board[fy][x] != ".":
                blockers += 1
    return blockers


def _validate_piece_move_reason(board, fx, fy, tx, ty, side):
    if not (_in_bounds(fx, fy) and _in_bounds(tx, ty)):
        return False, "Tọa độ đi ra ngoài bàn cờ."

    if fx == tx and fy == ty:
        return False, "Bạn chưa di chuyển quân cờ."

    piece = board[fy][fx]
    if piece == ".":
        return False, "Ô xuất phát không có quân cờ."

    if _piece_side(piece) != side:
        return False, "Bạn đang đi nhầm quân (không phải quân bên mình)."

    target = board[ty][tx]
    if _is_friend(piece, target):
        return False, "Không thể đi đè lên quân cùng phe."

    dx = tx - fx
    dy = ty - fy
    adx = abs(dx)
    ady = abs(dy)
    p = piece.lower()

    if p == "r":
        if fx != tx and fy != ty:
            return False, "Xe chỉ được đi ngang hoặc dọc."
        if _count_between_straight(board, fx, fy, tx, ty) > 0:
            return False, "Đường đi của Xe đang bị cản."
        return True, None

    if p == "c":
        if fx != tx and fy != ty:
            return False, "Pháo chỉ được đi ngang hoặc dọc."
        blockers = _count_between_straight(board, fx, fy, tx, ty)
        if target == ".":
            if blockers != 0:
                return False, "Pháo đi thường phải không có quân chắn giữa đường."
            return True, None
        if blockers != 1:
            return False, f"Pháo ăn quân cần đúng 1 quân chắn, hiện có {blockers}."
        return True, None

    if p == "n":
        if not ((adx == 1 and ady == 2) or (adx == 2 and ady == 1)):
            return False, "Mã phải đi theo hình chữ L."
        leg_x = fx + (dx // 2 if adx == 2 else 0)
        leg_y = fy + (dy // 2 if ady == 2 else 0)
        if board[leg_y][leg_x] != ".":
            return False, "Mã bị chặn chân."
        return True, None

    if p == "b":
        if not (adx == 2 and ady == 2):
            return False, "Tượng phải đi chéo 2 ô."
        if side == "w" and ty < 5:
            return False, "Tượng không được qua sông."
        if side == "b" and ty > 4:
            return False, "Tượng không được qua sông."
        eye_x, eye_y = fx + dx // 2, fy + dy // 2
        if board[eye_y][eye_x] != ".":
            return False, "Tượng bị chặn mắt."
        return True, None

    if p == "a":
        if not (adx == 1 and ady == 1):
            return False, "Sĩ phải đi chéo 1 ô."
        if not _palace_contains(side, tx, ty):
            return False, "Sĩ không được ra khỏi cung."
        return True, None

    if p == "k":
        if adx + ady != 1:
            return False, "Tướng chỉ đi 1 ô ngang hoặc dọc."
        if not _palace_contains(side, tx, ty):
            return False, "Tướng không được ra khỏi cung."
        return True, None

    if p == "p":
        forward = -1 if side == "w" else 1
        crossed = fy <= 4 if side == "w" else fy >= 5

        if dy == -forward:
            return False, "Tốt không được đi lùi."

        if dx == 0 and dy == forward:
            return True, None

        if crossed and adx == 1 and dy == 0:
            return True, None

        if not crossed and adx == 1 and dy == 0:
            return False, "Tốt chưa qua sông nên không được đi ngang."

        return False, "Nước đi của Tốt không hợp lệ."

    return False, "Loại quân cờ không xác định."


def _diff_cells(prev_board, cur_board):
    changes = []
    for y in range(10):
        for x in range(9):
            if prev_board[y][x] != cur_board[y][x]:
                changes.append((x, y, prev_board[y][x], cur_board[y][x]))
    return changes


def _infer_single_move(prev_board, cur_board, side):
    src = None
    dst = None

    for x, y, before, after in _diff_cells(prev_board, cur_board):
        if _piece_side(before) == side and after == ".":
            if src is None:
                src = (x, y)
            else:
                return None
        if _piece_side(after) == side and before != after:
            if dst is None:
                dst = (x, y)
            else:
                return None

    if src is None or dst is None or src == dst:
        return None
    return src[0], src[1], dst[0], dst[1]


def apply_ucci_move_to_fen_board(fen_string, move_ucci, side_to_move=None):
    board, side, rest = _parse_fen(fen_string)
    from_xy = _ucci_to_xy(move_ucci[:2])
    to_xy = _ucci_to_xy(move_ucci[2:4])

    fx, fy = from_xy
    tx, ty = to_xy
    piece = board[fy][fx]
    if piece == ".":
        raise ValueError(f"Ô xuất phát {move_ucci[:2]} không có quân")

    move_side = side_to_move if side_to_move in ("w", "b") else side
    if _piece_side(piece) != move_side:
        raise ValueError("Quân ở ô xuất phát không đúng lượt đi")

    board[fy][fx] = "."
    board[ty][tx] = piece

    next_side = "b" if move_side == "w" else "w"
    board_part = _board_to_fen_board_part(board)
    if rest:
        return f"{board_part} {next_side} {' '.join(rest)}"
    return f"{board_part} {next_side} - - 0 1"


def validate_opponent_transition(prev_fen, current_fen, opponent_side):
    if prev_fen is None or current_fen is None:
        return False, "Thiếu FEN trước đó để đối chiếu nước đi.", None
    try:
        prev_board, _, _ = _parse_fen(prev_fen)
        cur_board, _, _ = _parse_fen(current_fen)
    except ValueError as exc:
        return False, f"FEN không hợp lệ: {exc}", None

    if _board_equals(prev_board, cur_board):
        return False, "Chưa phát hiện thay đổi bàn cờ sau lượt người chơi.", None

    pseudo_candidates = []
    for move in _gen_pseudo_moves(prev_board, opponent_side):
        moved = _apply_move(prev_board, move)
        if _board_equals(moved, cur_board):
            pseudo_candidates.append(move)

    if not pseudo_candidates:
        inferred = _infer_single_move(prev_board, cur_board, opponent_side)
        if inferred is not None:
            fx, fy, tx, ty = inferred
            ok, reason = _validate_piece_move_reason(prev_board, fx, fy, tx, ty, opponent_side)
            piece_name = _piece_name_vi(prev_board[fy][fx])
            move_label = f"{_to_ucci(fx, fy)}{_to_ucci(tx, ty)}"
            if not ok:
                return False, f"{piece_name} đi {move_label} sai luật: {reason}", None
            return False, (
                f"Nước đi {move_label} không khớp trạng thái bàn cờ hợp lệ "
                "(có thể nhận diện nhầm quân hoặc thiếu quân trên ảnh)."
            ), None

        changed_count = len(_diff_cells(prev_board, cur_board))
        return (
            False,
            (
                "Không suy ra được đúng 1 nước đi hợp lệ từ ảnh "
                f"(số ô thay đổi: {changed_count}). Vui lòng sắp lại quân và chụp lại."
            ),
            None,
        )

    legal_moves = _gen_legal_moves(prev_board, opponent_side)
    legal_candidates = [mv for mv in legal_moves if mv in pseudo_candidates]
    if not legal_candidates:
        return False, "Nước đi khiến tướng của bạn bị chiếu ngay sau khi đi (tự hở tướng).", None

    chosen = legal_candidates[0]
    fx, fy, tx, ty = chosen
    move_label = f"{_to_ucci(fx, fy)}{_to_ucci(tx, ty)}"
    return True, None, move_label



class WukongEngine:
    def __init__(self, engine_path="C:\\Program Files\\nodejs\\node.exe", uci_js_path="wukong-xiangqi-main/wukong-xiangqi-main/src/engine/uci.js", threads=1, hash_mb=64):
        self.engine_path = engine_path
        self.uci_js_path = uci_js_path
        self.hash_mb = max(16, int(hash_mb))
        self.engine = None

    def start(self):
        self.engine = subprocess.Popen(
            [self.engine_path, self.uci_js_path],
            universal_newlines=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        )
        self.engine.stdin.write("uci\n")
        self.engine.stdin.write(f"setoption name Hash value {self.hash_mb}\n")
        self.engine.stdin.write("isready\n")
        self.engine.stdin.flush()

    def set_strength(self, elo=None, skill_level=None, limit_strength=None):
        pass

    def stop(self):
        if self.engine is None: return
        try:
            self.engine.stdin.write("quit\n")
            self.engine.stdin.flush()
        except Exception:
            pass

    def get_best_move(self, fen_string, think_time_ms, keep_alive_cb=None, timeout_sec=None, start_fen=None, move_history=None):
        if self.engine is None:
            return None, " LỖI: Engine chưa được khởi tạo."
            
        if start_fen and move_history is not None:
            moves_str = " ".join(move_history)
            self.engine.stdin.write(f"position fen {start_fen} moves {moves_str}\n")
        else:
            self.engine.stdin.write(f"position fen {fen_string}\n")
        self.engine.stdin.write(f"go movetime {think_time_ms}\n")
        self.engine.stdin.flush()
        if keep_alive_cb: keep_alive_cb()
        game_over_msg = None
        while True:
            line = self.engine.stdout.readline().strip()
            if keep_alive_cb: keep_alive_cb()
            if not line:
                if self.engine.poll() is not None: return None, " LỖI: Wukong đã thoát."
                continue
            parts = line.split()
            if "score" in parts and "mate" in parts:
                mate_idx = parts.index("mate")
                if mate_idx + 1 < len(parts):
                    mate_val = parts[mate_idx + 1]
                    if mate_val == "1": game_over_msg = " CHIẾU TƯỚNG HẾT CỜ! (MÁY THẮNG)!"
                    elif mate_val in ("-1", "0"): game_over_msg = " MÁY BỊ CHIẾU BÍ VÀ SẮP THUA!"
            if line.startswith("bestmove"):
                best_move = parts[1] if len(parts) > 1 else ""
                if best_move in ("(none)", "0000"): return None, " BẠN ĐÃ CHIẾU BÍ TRƯỚC AI!"
                return best_move, game_over_msg


class EleeyeEngine:
    def __init__(self, engine_path="eleeye.exe"):
        self.engine_path = engine_path
        self.engine = None

    def start(self):
        self.engine = subprocess.Popen(
            self.engine_path,
            universal_newlines=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        )
        self.engine.stdin.write("ucci\n")
        self.engine.stdin.write("isready\n")
        self.engine.stdin.flush()

    def set_strength(self, elo=None, skill_level=None, limit_strength=None):
        pass

    def stop(self):
        if self.engine is None: return
        try:
            self.engine.stdin.write("quit\n")
            self.engine.stdin.flush()
        except:
            pass

    def get_best_move(self, fen_string, think_time_ms, keep_alive_cb=None, timeout_sec=None, start_fen=None, move_history=None):
        if self.engine is None:
            return None, " LỖI: Engine chưa được khởi tạo."
            
        if start_fen and move_history is not None:
            moves_str = " ".join(move_history)
            self.engine.stdin.write(f"position fen {start_fen} moves {moves_str}\n")
        else:
            self.engine.stdin.write(f"position fen {fen_string}\n")
        self.engine.stdin.write(f"go time {think_time_ms}\n")
        self.engine.stdin.flush()
        if keep_alive_cb: keep_alive_cb()
        game_over_msg = None
        while True:
            line = self.engine.stdout.readline().strip()
            if keep_alive_cb: keep_alive_cb()
            if not line:
                if self.engine.poll() is not None: return None, " LỖI: Eleeye đã thoát."
                continue
            parts = line.split()
            if "score" in parts and "mate" in parts:
                mate_idx = parts.index("mate")
                if mate_idx + 1 < len(parts):
                    if parts[mate_idx + 1] == "1": game_over_msg = " CHIẾU TƯỚNG HẾT CỜ! MÁY THẮNG!"
            if line.startswith("bestmove"):
                best_move = parts[1] if len(parts) > 1 else ""
                if best_move in ("(none)", "0000", ""): return None, " BẠN ĐÃ CHIẾU BÍ TRƯỚC AI!"
                return best_move, game_over_msg
            elif line.startswith("nobestmove"):
                return None, " BẠN ĐÃ CHIẾU BÍ TRƯỚC AI!"