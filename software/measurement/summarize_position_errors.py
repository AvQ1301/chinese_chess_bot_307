"""Convert a pasted measurement log into CSV and an Excel workbook (stdlib only)."""
import csv
import math
import re
import statistics as stats
import sys
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED


def write_xlsx(path, sheets):
    def col(n):
        result = ''
        while n:
            n, r = divmod(n - 1, 26)
            result = chr(65 + r) + result
        return result

    with ZipFile(path, 'w', ZIP_DEFLATED) as z:
        overrides = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' + overrides + '</Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        names = ''.join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _) in enumerate(sheets, 1))
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + names + '</sheets></workbook>')
        rels = ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + rels + '</Relationships>')
        for i, (_, rows) in enumerate(sheets, 1):
            content = []
            for r, values in enumerate(rows, 1):
                cells = []
                for c, value in enumerate(values, 1):
                    ref = f'{col(c)}{r}'
                    if isinstance(value, (int, float)):
                        cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                    else:
                        cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
                content.append(f'<row r="{r}">' + ''.join(cells) + '</row>')
            width = len(rows[0])
            z.writestr(f'xl/worksheets/sheet{i}.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="' + str(width) + '" width="22" customWidth="1"/></cols><sheetData>' + ''.join(content) + f'</sheetData><autoFilter ref="A1:{col(width)}{len(rows)}"/></worksheet>')


def main(source, destination):
    destination.mkdir(exist_ok=True)
    pattern = re.compile(r'^(\d+)\. (\w+) -> ([A-J][1-9]): dX=([+-]?[\d.]+), dY=([+-]?[\d.]+), sai số=([\d.]+) mm \(([\d.]+) px\), (\w+)\s*$')
    captures, pending, ignored = [], [], []
    for line_no, line in enumerate(source.read_text(encoding='utf-8-sig').splitlines(), 1):
        match = pattern.match(line)
        if match:
            n, piece, grid, dx, dy, error, px, status = match.groups()
            pending.append([int(n), piece, grid, *map(float, (dx, dy, error, px)), status])
        elif line.startswith('Đã lưu lần chụp '):
            capture_id = re.search(r'\d+', line).group()
            captures.append((capture_id, pending))
            pending = []
        elif line.strip():
            ignored.append((line_no, line))
    if pending:
        captures.append(('khong_co_ma', pending))
    rows = [[i, capture_id, *row] for i, (capture_id, batch) in enumerate(captures, 1) for row in batch]
    assert rows, 'No measurement rows found'
    valid = [r for r in rows if r[-1] == 'ok']

    def summary(items):
        errors = [r[7] for r in items]
        return [len(items), *[round(v, 4) for v in (
            stats.mean(r[5] for r in items), stats.mean(r[6] for r in items),
            stats.mean(errors), stats.stdev(errors) if len(errors) > 1 else 0,
            min(errors), max(errors), math.sqrt(stats.mean(e * e for e in errors)))]]

    metrics = ['Số mẫu', 'dX TB (mm)', 'dY TB (mm)', 'Sai số TB (mm)', 'ĐLC mẫu (mm)', 'Min (mm)', 'Max (mm)', 'RMS (mm)']
    detail = [['Lần chụp', 'Mã lần chụp', 'STT trong ảnh', 'Quân cờ', 'Giao điểm', 'dX (mm)', 'dY (mm)', 'Sai số (mm)', 'Sai số (px)', 'Trạng thái'], *rows]
    groups = defaultdict(list)
    for row in valid:
        groups[(row[4], row[3])].append(row)
    by_grid = [['Giao điểm', 'Quân cờ', *metrics], *[[*key, *summary(items)] for key, items in sorted(groups.items())]]
    by_capture = [['Lần chụp', 'Mã lần chụp', *metrics]]
    for i, (capture_id, _) in enumerate(captures, 1):
        items = [r for r in valid if r[0] == i]
        if items:
            by_capture.append([i, capture_id, *summary(items)])
    overview = [['Phạm vi', *metrics], ['Tất cả dòng ok', *summary(valid)]]
    notes = [['Mục', 'Nội dung'],
             ['Nguồn', str(source)],
             ['Số dòng đo', len(rows)], ['Số lần chụp', len(captures)],
             ['Độ chính xác nguồn', 'Dùng số đã làm tròn 2 chữ số trong log; không trộn CSV có sẵn.'],
             ['Ý nghĩa', 'Sai lệch vị trí quân đặt bằng tay so với giao điểm gần nhất; không phải sai số chuyển động robot.'],
             ['Mẫu lặp', 'Mỗi quân trong mỗi ảnh là một mẫu; các ảnh có thể lặp lại cùng một vị trí, không phải các lần đặt độc lập.'],
             ['Trạng thái ok', 'Gán được giao điểm theo thuật toán, không có nghĩa đạt dung sai.'],
             ['ĐLC mẫu', 'Độ lệch chuẩn mẫu của sai số tổng, mẫu số n-1; ghi 0 khi n=1, không đủ để đánh giá độ phân tán.'],
             ['RMS', 'Căn bậc hai của trung bình bình phương sai số tổng đã ghi trong log.']]
    for i, (_, batch) in enumerate(captures, 1):
        numbers = [r[0] for r in batch]
        if numbers != list(range(1, max(numbers, default=0) + 1)):
            notes.append(['Thiếu dữ liệu', f'Lần chụp {i}: STT có trong log {numbers}; không tự bổ sung dòng thiếu.'])
    notes.extend([f'Dòng nguồn bỏ qua {n}', line] for n, line in ignored)
    sheets = [('Tong quan', overview), ('Chi tiet', detail), ('Theo giao diem va quan', by_grid), ('Theo lan chup', by_capture), ('Ghi chu', notes)]
    for name, table in sheets:
        with (destination / f'{name}.csv').open('w', newline='', encoding='utf-8-sig') as handle:
            csv.writer(handle).writerows(table)
    write_xlsx(destination / 'Bang_tong_hop_sai_so.xlsx', sheets)
    # Check generated XML structure and detailed row count.
    from xml.etree import ElementTree as ET
    with ZipFile(destination / 'Bang_tong_hop_sai_so.xlsx') as z:
        for name in z.namelist():
            ET.fromstring(z.read(name))
        root = ET.fromstring(z.read('xl/worksheets/sheet2.xml'))
        assert len(root.findall('.//{*}row')) == len(rows) + 1
    print('SUMMARY', overview)
    print('CAPTURES', len(captures), 'ROWS', len(rows), 'GROUPS', len(groups))
    print('NOTES', notes[-3:])
    print('OUTPUT', destination.resolve())


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(Path(sys.argv[1]), Path(sys.argv[2]))
