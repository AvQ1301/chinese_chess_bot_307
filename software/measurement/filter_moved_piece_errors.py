"""Extract inferred inter-grid moves from consecutive saved measurements."""
import csv
import math
import statistics
import sys
from collections import Counter, OrderedDict
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from software.measurement.summarize_position_errors import write_xlsx


def find_moves(before, after):
    """Pair unique departures/arrivals of the same class; omit stationary keys."""
    old_counts = Counter((r['piece'], r['grid']) for r in before)
    new_counts = Counter((r['piece'], r['grid']) for r in after)
    removed = list((old_counts - new_counts).elements())
    added = list((new_counts - old_counts).elements())
    moves = []
    for piece, end in added:
        starts = [grid for cls, grid in removed if cls == piece]
        ends = [grid for cls, grid in added if cls == piece]
        if len(starts) == len(ends) == 1 and starts[0] != end:
            candidates = [r for r in after if r['piece'] == piece and r['grid'] == end]
            if len(candidates) == 1 and old_counts[(piece, starts[0])] == 1:
                moves.append((starts[0], candidates[0]))
    return moves, removed, added


def main():
    source = Path('bang_tong_hop_sai_so/Chi tiet.csv')
    captures = OrderedDict()
    with source.open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            record = dict(piece=row['Quân cờ'], grid=row['Giao điểm'],
                          dx=float(row['dX (mm)']), dy=float(row['dY (mm)']),
                          error=float(row['Sai số (mm)']), px=float(row['Sai số (px)']),
                          status=row['Trạng thái'], capture=row['Mã lần chụp'],
                          shot=int(row['Lần chụp']))
            captures.setdefault(record['capture'], []).append(record)
    header = ['STT', 'Lần chụp', 'Mã ảnh trước', 'Mã ảnh sau', 'Quân di chuyển',
              'Từ ô', 'Đến ô', 'dX (mm)', 'dY (mm)', 'Sai số (mm)', 'Sai số (px)', 'Cách xác định']
    table = [header]
    audit = [['Mã ảnh trước', 'Mã ảnh sau', 'Biến mất (loại, ô)', 'Xuất hiện (loại, ô)', 'Số quân di chuyển ghép được']]
    previous, previous_id = None, None
    for capture_id, current in captures.items():
        if previous is not None:
            moves, removed, added = find_moves(previous, current)
            for start, row in moves:
                if row['status'] != 'ok':
                    continue
                table.append([len(table), row['shot'], previous_id, capture_id,
                              row['piece'], start, row['grid'], row['dx'], row['dy'],
                              row['error'], row['px'], 'Suy ra đổi ô giữa hai ảnh'])
            audit.append([previous_id, capture_id, str(removed), str(added), len(moves)])
        previous, previous_id = current, capture_id
    errors = [r[9] for r in table[1:]]
    summary = [['Chỉ tiêu', 'Giá trị'], ['Số mẫu quân đổi ô', len(errors)],
               ['Sai số trung bình (mm)', statistics.mean(errors)],
               ['Min (mm)', min(errors)], ['Max (mm)', max(errors)],
               ['ĐLC mẫu (mm)', statistics.stdev(errors)],
               ['RMS (mm)', math.sqrt(statistics.mean(e*e for e in errors))]]
    notes = [['Mục', 'Nội dung'],
             ['Nguồn', str(source)],
             ['Quy tắc', 'So sánh hai ảnh liên tiếp; chỉ lấy dòng ảnh sau khi một loại quân biến mất ở ô cũ và xuất hiện ở ô mới, ghép cặp duy nhất.'],
             ['Quân đứng yên', 'Cùng loại và cùng ô ở cả hai ảnh: loại khỏi bảng, dù dX/dY dao động.'],
             ['Giới hạn', 'Không xác định dịch chuyển trong cùng ô, đổi chỗ hai quân cùng loại, hoặc các ghép cặp mơ hồ. Nhận diện nhầm có thể tạo đổi ô giả.'],
             ['Ảnh đầu', 'Chỉ dùng làm mốc, không ghi sai số quân trong ảnh đầu. Dòng số 1 ảnh đầu bị thiếu trong nguồn.'],
             ['Nhiều quân di chuyển', 'Nếu có nhiều cặp duy nhất giữa hai ảnh, giữ từng quân, không tự chọn một quân.'],
             ['Độ chính xác', 'Số liệu lấy từ log đã làm tròn 2 chữ số, sai số quân đặt bằng tay so với giao điểm gần nhất.']]
    destination = Path('bang_tong_hop_sai_so/chi_quan_di_chuyen')
    destination.mkdir(exist_ok=True)
    sheets = [('Quan di chuyen', table), ('Tong hop', summary), ('Doi chieu', audit), ('Ghi chu', notes)]
    for name, rows in sheets:
        with (destination / (name + '.csv')).open('w', encoding='utf-8-sig', newline='') as handle:
            csv.writer(handle).writerows(rows)
    path = destination / 'Sai_so_quan_di_chuyen.xlsx'
    write_xlsx(path, sheets)
    # Every retained measurement must correspond to a real source row at a new grid.
    for row in table[1:]:
        assert row[5] != row[6]
        assert any(r['piece'] == row[4] and r['grid'] == row[6] and r['error'] == row[9]
                   for r in captures[row[3]])
    print(summary)
    print(path)


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    main()
