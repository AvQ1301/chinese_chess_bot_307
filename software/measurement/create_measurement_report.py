"""Build a Vietnamese Word report using standard OOXML, without dependencies."""
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

OUT = Path('Phuong_phap_do_sai_lech_vi_tri_quan_co.docx')
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
body = []
links = []


def run(text, bold=False):
    prop = '<w:rPr><w:b/></w:rPr>' if bold else ''
    return f'<w:r>{prop}<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>'


def para(text, style=None, bold=False):
    prop = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ''
    body.append(f'<w:p>{prop}{run(text, bold)}</w:p>')


def heading(text):
    para(text, 'Heading1')


def sub(text):
    para(text, 'Heading2')


def equation(text):
    body.append('<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="100" w:after="120"/></w:pPr>'
                '<m:oMath><m:r><m:rPr><m:sty m:val="p"/></m:rPr><m:t>'
                + escape(text) + '</m:t></m:r></m:oMath></w:p>')


def table(headers, rows, widths):
    grid = ''.join(f'<w:gridCol w:w="{n}"/>' for n in widths)
    content = []
    for index, row in enumerate([headers, *rows]):
        cells = []
        for text, width in zip(row, widths):
            shade = '<w:shd w:fill="E8EEF5"/>' if index == 0 else ''
            cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}'
                         '<w:vAlign w:val="center"/></w:tcPr><w:p><w:pPr>'
                         '<w:spacing w:after="60" w:line="260" w:lineRule="auto"/>'
                         '</w:pPr>' + run(text, index == 0) + '</w:p></w:tc>')
        repeat = '<w:tblHeader/>' if index == 0 else ''
        content.append('<w:tr><w:trPr><w:cantSplit/>' + repeat + '</w:trPr>' + ''.join(cells) + '</w:tr>')
    borders = ''.join(f'<w:{side} w:val="single" w:sz="4" w:color="B8C4D0"/>'
                      for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'))
    body.append('<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblLayout w:type="fixed"/>'
                '<w:tblBorders>' + borders + '</w:tblBorders><w:tblCellMar>'
                '<w:top w:w="75" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
                '<w:bottom w:w="75" w:type="dxa"/><w:right w:w="100" w:type="dxa"/>'
                '</w:tblCellMar></w:tblPr><w:tblGrid>' + grid + '</w:tblGrid>' + ''.join(content) + '</w:tbl>')
    para('')


def page():
    body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')


def reference(text, label, url):
    rid = 'rIdLink' + str(len(links) + 1)
    links.append((rid, url))
    body.append('<w:p><w:pPr><w:spacing w:after="140"/></w:pPr>' + run(text + ' ')
                + f'<w:hyperlink r:id="{rid}"><w:r><w:rPr><w:color w:val="0563C1"/>'
                '<w:u w:val="single"/></w:rPr><w:t>' + escape(label)
                + '</w:t></w:r></w:hyperlink></w:p>')


para('PHƯƠNG PHÁP ĐO SAI LỆCH\nVỊ TRÍ QUÂN CỜ', 'Title')
para('Đo lường thị giác 2D sử dụng hiệu chỉnh phối cảnh và lưới điểm tham chiếu', 'Subtitle')
para('Tài liệu cơ sở cho phần phương pháp và đánh giá thực nghiệm trong bài báo', 'Subtitle')
heading('1. Tên gọi, mục tiêu và phạm vi')
para('Tên đề xuất: Phương pháp đo độ lệch vị trí quân cờ trên mặt phẳng bằng thị giác máy tính, sử dụng hiệu chỉnh phối cảnh và lưới điểm tham chiếu.')
para('Tên tiếng Anh: Vision-based planar placement-error measurement using homography and a reference grid.')
para('Đây là phương pháp đo quang học không tiếp xúc. Camera ghi ảnh bàn cờ; YOLO phát hiện quân; tâm hộp bao được dùng để xấp xỉ tâm quân. Độ lệch giữa tâm quân và giao điểm tham chiếu được quy đổi từ pixel sang milimét.')
table(['Đại lượng', 'Ý nghĩa và điều kiện đánh giá'], [
    ['Độ lệch vị trí quân cờ', 'Khoảng cách giữa tâm quân ước lượng và giao điểm tham chiếu trên mặt phẳng bàn. Đây là đầu ra trực tiếp của chương trình.'],
    ['Sai số của hệ đo camera', 'Chênh lệch giữa phép đo camera và giá trị tham chiếu độc lập; cần thí nghiệm kiểm chứng riêng.'],
    ['Sai số đặt quân của robot', 'Độ lệch sau khi robot thực sự đặt quân vào đích đã biết, được đánh giá bằng hệ đo đã kiểm chứng.'],
], [2900, 6400])
sub('Mức độ phổ biến')
para('Các kỹ thuật nền gồm hiệu chỉnh phối cảnh, hiệu chuẩn bằng mẫu phẳng và đo vị trí bằng camera đã được nghiên cứu lâu trong thị giác máy tính và robotics [1–3]. Quy trình cụ thể của hệ thống này là một ứng dụng của các kỹ thuật đó; mức độ phổ biến không thay thế việc kiểm chứng độ tin cậy của hệ đo.')
para('Dữ liệu đang xét được thu khi người dùng di chuyển quân bằng tay. Phạm vi kết luận hiện tại là ước lượng độ lệch vị trí 2D; chưa bao gồm độ chính xác chuyển động robot, quỹ đạo, độ cao hay góc đặt quân.')

page()
heading('2. Cơ sở khoa học và mô hình tính toán')
sub('2.1. Hiệu chỉnh phối cảnh mặt phẳng')
para('Ảnh được cắt vuông ở giữa và đổi kích thước. Người dùng chọn bốn góc ngoài bàn cờ để xây dựng ma trận homography H, ánh xạ ảnh nhìn nghiêng sang mặt phẳng ảnh đã hiệu chỉnh. Quan hệ tọa độ có dạng [1]:')
equation('s [u′, v′, 1]ᵀ = H [u, v, 1]ᵀ')
para('Trong đó (u, v) là tọa độ ảnh đầu vào, (u′, v′) là tọa độ sau biến đổi, s là hệ số đồng nhất. Bước này là hiệu chỉnh phối cảnh; code hiện tại chưa ước lượng nội tại camera hoặc các hệ số méo ống kính.')
sub('2.2. Xây dựng hệ mốc và quy đổi đơn vị')
para('Trên ảnh bàn trống, thuật toán tìm đường ngang/dọc, xác định và lưu 90 giao điểm A1–J9. Tọa độ mm được suy ra từ tọa độ ảnh và các khoảng cách A1–A9, A1–J1 khai báo trong config.py. Giá trị hiện tại là 238 mm và 240 mm; cần xác nhận bằng phép đo thực giữa các giao điểm ngoài cùng.')
para('Với D gồm các hàng [uⱼ, vⱼ, 1] và B gồm các hàng [Xⱼ, Yⱼ], chương trình ước lượng hệ số affine C theo bình phương tối thiểu:')
equation('C* = arg min_C ‖DC − B‖²_F ;     j = 1, …, 90')
para('Các tọa độ mm này không phải 90 điểm được khảo sát độc lập. Do đó, phần dư khớp nhỏ chỉ thể hiện mức phù hợp với tọa độ được tạo, chưa xác nhận độ chính xác vật lý của hệ đo.')
sub('2.3. Ước lượng tâm và tính độ lệch')
equation('u_c = (u_min + u_max)/2 ;     v_c = (v_min + v_max)/2')
para('Tâm hộp bao YOLO (u_c, v_c) xấp xỉ tâm quân. Với giao điểm tham chiếu (u_g, v_g), dùng quy ước vector hàng và A là hai hàng đầu của C*:')
equation('[ΔX, ΔY] = [u_c − u_g, v_c − v_g] A')
equation('e = √(ΔX² + ΔY²)')
para('Phép tính dùng vector độ lệch nên thành phần tịnh tiến triệt tiêu. ΔX, ΔY có dấu theo hệ trục đã quy ước; e là độ lệch tổng, đơn vị mm. Tỷ lệ hiện tại xấp xỉ 0,45 mm/pixel trên ảnh hiệu chỉnh, không phải độ chính xác hay độ không đảm bảo của phép đo.')

page()
heading('3. Hiệu quả và các giới hạn của phương pháp')
para('Phương pháp phù hợp để xây dựng một hệ đo thử nghiệm có chi phí thấp, không tiếp xúc, tận dụng camera sẵn có và lưu được ảnh đối chứng. Khả năng phát hiện độ lệch hữu ích đến mức nào phải được xác nhận theo dung sai sử dụng và độ không đảm bảo của hệ đo.')
table(['Nguồn ảnh hưởng', 'Hệ quả và cách kiểm soát'], [
    ['Tâm hộp bao YOLO', 'Bóng, che khuất và hộp bao không sát có thể làm lệch tâm. Cần đối chiếu tâm hình học hoặc thử phương pháp tách biên và khớp đường tròn.'],
    ['Méo ống kính', 'Homography chưa hiệu chỉnh đầy đủ méo xuyên tâm/tiếp tuyến. Nên hiệu chuẩn nội tại và hiệu chỉnh méo ảnh trước bước phối cảnh [2, 4].'],
    ['Chiều cao quân cờ', 'Mặt trên quân nằm ngoài mặt phẳng bàn, có thể gây sai lệch phối cảnh. Kiểm tra ảnh hưởng của độ cao và góc nhìn.'],
    ['Mốc và kích thước bàn', 'Sai vị trí giao điểm hoặc sai khoảng cách khai báo làm sai tỷ lệ quy đổi. Cần đo kích thước thực và kiểm tra mốc ở nhiều vùng bàn.'],
    ['Giao điểm gần nhất', 'Quân đặt nhầm ô vẫn có thể có độ lệch nhỏ. Khi đánh giá thao tác, phải ghi ô đích yêu cầu riêng.'],
    ['Camera hoặc bàn dịch chuyển', 'Mốc cũ không còn tương ứng với ảnh mới. Cố định cơ khí và hiệu chuẩn lại khi cấu hình thay đổi.'],
], [2700, 6600])
para('Điều kiện “ok” trong phần mềm chỉ cho biết phép gán giao điểm thỏa ngưỡng và không có xung đột được phát hiện. Nó không chứng nhận mẫu đạt dung sai, và độ tin cậy YOLO cũng không phải độ không đảm bảo tính bằng mm.')
para('Độ lặp lại, độ lệch so với tham chiếu và độ không đảm bảo đo cần được phân biệt. NIST khuyến nghị đánh giá các thành phần ảnh hưởng, kể cả ảnh hưởng có tính hệ thống, khi diễn giải kết quả đo [5, 6].')

page()
heading('4. Dữ liệu thực nghiệm hiện có')
para('Bảng dưới sử dụng các kết quả đã tổng hợp từ nhật ký người dùng cung cấp trong phiên làm việc: 47 quan sát được lọc ngoại tuyến là quân thay đổi giao điểm giữa hai ảnh liên tiếp. Đây không phải khẳng định có 47 lần thử độc lập và không đại diện cho toàn bộ dữ liệu có thể được ghi thêm sau đó.')
table(['Chỉ tiêu', 'Giá trị'], [
    ['Số quan sát quân đổi ô được giữ lại', '47'],
    ['Độ lệch vị trí trung bình', '5,254 mm'],
    ['Độ lệch nhỏ nhất', '0,690 mm'],
    ['Độ lệch lớn nhất', '10,540 mm'],
    ['Độ lệch chuẩn mẫu của độ lệch tổng', '2,145 mm'],
    ['RMS độ lệch tổng', '5,667 mm'],
], [6500, 2800])
para('Các thống kê được tính từ số liệu trong log đã làm tròn hai chữ số thập phân. Quân do người dùng đặt/di chuyển bằng tay; giá trị trên là độ lệch tâm quân ước lượng so với giao điểm được suy ra từ ảnh sau. Chưa thể dùng chúng làm sai số chuyển động robot hoặc sai số đã kiểm định của camera.')
sub('Quy tắc chỉ lấy quân di chuyển')
para('Bộ lọc so sánh loại quân và nhãn giao điểm giữa hai ảnh liên tiếp. Khi một loại quân biến mất ở ô cũ và xuất hiện ở ô mới, với cặp ghép duy nhất, giữ kết quả của quân đó ở ảnh sau. Quân cùng loại và cùng ô trong hai ảnh bị loại khỏi bảng, dù tọa độ dao động nhẹ.')
para('Ảnh đầu chỉ làm mốc. Bộ lọc không xác định được việc chỉnh quân trong cùng một ô, đổi chỗ hai quân cùng loại hoặc ghép cặp mơ hồ. Cần đối chiếu ảnh để loại các đổi ô giả do nhận diện sai. Dữ liệu nguồn bị thiếu dòng số 1 của ảnh đầu; không bổ sung giá trị giả định.')
para('Phân biệt triển khai: bản “Xu ly sai so” được khôi phục vẫn đo tất cả quân trong mỗi ảnh khi nhấn Space. Bảng 47 quan sát là kết quả lọc log sau khi thu dữ liệu, không phải đầu ra tự động chỉ đo quân di chuyển của chương trình chụp.')
sub('Cách diễn giải trong bài báo')
para('“Trên tập 47 quan sát quân thay đổi giao điểm được lọc từ nhật ký, độ lệch vị trí ước lượng có trung bình 5,254 mm và RMS 5,667 mm. Kết quả phản ánh độ lệch của các quân được di chuyển bằng tay theo hệ đo thị giác hiện tại. Độ chính xác của hệ đo cần được kiểm chứng độc lập trước khi dùng để đánh giá thao tác đặt quân của robot.”')

page()
heading('5. Thiết kế thực nghiệm để kiểm chứng')
sub('5.1. Kiểm chứng phép đo bằng tham chiếu độc lập')
para('Tạo các độ dịch chuyển đã biết theo X và Y bằng bàn dịch chuyển có vạch chia, đồ gá được đo kiểm hoặc phương tiện tham chiếu phù hợp. So sánh vị trí/độ lệch đo bằng camera với tham chiếu ở giữa bàn, gần cạnh và các góc. Không dùng lại chính các điểm khớp để thay thế tập kiểm chứng độc lập.')
sub('5.2. Tách dao động phép đo khỏi dao động đặt quân')
para('Giữ quân cố định và chụp lặp, chẳng hạn 30 ảnh cho mỗi vị trí thử, để tính độ lệch chuẩn X/Y của phép đo. Sau đó thực hiện một thí nghiệm riêng gồm nhiều lần nhấc và đặt lại quân. Số lần lặp này là đề xuất thực hành, không phải yêu cầu tiêu chuẩn. Báo cáo rõ số vị trí, số lần đặt và số ảnh mỗi lần.')
sub('5.3. Đánh giá theo yêu cầu của tác vụ')
para('Xác định trước dung sai T và ô đích yêu cầu. Khi thử robot, ghi mỗi lần robot thực sự di chuyển và thả quân; so sánh tâm quân với đúng đích đó. Đặt nhầm ô phải được ghi là thất bại, không tự thay bằng giao điểm gần nhất. Báo cáo cả số lần không nhận diện được hoặc không ghép được quân.')
equation('ē = (1/N) Σᵢ eᵢ ;     RMS = √[(1/N) Σᵢ eᵢ²]')
equation('s_e = √[Σᵢ(eᵢ − ē)²/(N − 1)]')
para('Ngoài trung bình, RMS, độ lệch chuẩn và giá trị lớn nhất, nên báo cáo tỷ lệ đạt dung sai. Nêu rõ mẫu số: tỷ lệ đạt trong các mẫu đo hợp lệ, và tỷ lệ thành công trên tổng số lần thử. Không diễn giải độ lệch chuẩn gộp nhiều vị trí thành độ lặp lại tại một vị trí.')
sub('5.4. Điều kiện cần ghi để tái lập thí nghiệm')
para('Ghi loại camera, độ phân giải ảnh gốc, bước cắt/resize, vị trí và góc camera, ánh sáng, kích thước bàn và quân, phiên bản mô hình YOLO, ngưỡng phát hiện, phương pháp chọn mốc, quy tắc loại mẫu, ô đích và dữ liệu ảnh gốc. Khi công bố kết quả theo mm, trình bày cách kiểm chứng tỷ lệ quy đổi và các nguồn không đảm bảo chính [6].')
para('Với dữ liệu hiện có, kết luận phù hợp là đánh giá bước đầu về khả năng ước lượng độ lệch vị trí quân cờ. Việc xác nhận hiệu quả đo lường và dùng hệ thống để đánh giá robot cần các kiểm chứng trên.')

page()
heading('6. Đoạn mô tả phương pháp có thể dùng trong bài báo')
para('“Nghiên cứu sử dụng phương pháp đo vị trí không tiếp xúc dựa trên thị giác máy tính để ước lượng độ lệch của quân cờ so với lưới tham chiếu. Ảnh được hiệu chỉnh phối cảnh bằng phép biến đổi homography xây dựng từ bốn góc bàn cờ. Tọa độ của 90 giao điểm được ghi nhận trên ảnh bàn trống. Tâm hộp bao phát hiện bởi YOLO được sử dụng làm ước lượng tâm quân cờ. Vector sai lệch giữa tâm quân và giao điểm tham chiếu được quy đổi từ pixel sang milimét bằng phần tuyến tính của phép biến đổi affine. Độ lệch vị trí được biểu diễn bằng khoảng cách Euclid trên mặt phẳng bàn cờ. Đối với tập dữ liệu chỉ xét quân di chuyển, các quan sát được lọc ngoại tuyến bằng cách đối chiếu loại quân và giao điểm giữa hai ảnh liên tiếp.”')
para('Khi sử dụng đoạn mô tả này, chỉ bổ sung kết quả kiểm chứng và điều kiện thí nghiệm đã thực sự thực hiện. Trích dẫn các kỹ thuật nền và công khai giới hạn của cách xác định tâm quân, giao điểm đích và phép quy đổi mm.')
heading('Tài liệu tham khảo')
reference('[1] OpenCV. Basic concepts of the homography explained with code.',
          'Tài liệu chính thức', 'https://docs.opencv.org/4.13.0/d9/dab/tutorial_homography.html')
reference('[2] Zhang, Z. (2000). A Flexible New Technique for Camera Calibration. IEEE Transactions on Pattern Analysis and Machine Intelligence.',
          'Trang công bố của tác giả tại Microsoft Research', 'https://www.microsoft.com/en-us/research/publication/a-flexible-new-technique-for-camera-calibration/')
reference('[3] Motta, J. M. S. T., de Carvalho, G. C., & McMaster, R. S. (2001). Robot calibration using a 3D vision-based measurement system with a single camera. Robotics and Computer-Integrated Manufacturing, 17(6), 487–497. DOI: 10.1016/S0736-5845(01)00024-2.',
          'Trang bài báo', 'https://www.sciencedirect.com/science/article/pii/S0736584501000242')
reference('[4] OpenCV. Camera Calibration.', 'Tài liệu chính thức',
          'https://docs.opencv.org/4.13.0/dc/dbb/tutorial_py_calibration.html')
reference('[5] Taylor, B. N., & Kuyatt, C. E. (1994). NIST Technical Note 1297, Appendix D.1: Terminology.',
          'Thuật ngữ đo lường', 'https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-appendix-d1-terminology')
reference('[6] Taylor, B. N., & Kuyatt, C. E. (1994). NIST Technical Note 1297, Section 5: Combined Standard Uncertainty.',
          'Độ không đảm bảo chuẩn tổng hợp', 'https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-5-combined-standard-uncertainty')

styles = f'''<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>
<w:sz w:val="24"/><w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="110" w:line="276" w:lineRule="auto"/><w:widowControl/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="center"/><w:keepNext/><w:spacing w:before="120" w:after="160"/></w:pPr><w:rPr><w:b/><w:sz w:val="34"/><w:color w:val="17365D"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="center"/><w:keepNext/></w:pPr><w:rPr><w:i/><w:sz w:val="23"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="180" w:after="110"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/><w:color w:val="17365D"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="140" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style></w:styles>'''
section = '<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader"/><w:footerReference w:type="default" r:id="rIdFooter"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1050" w:right="1200" w:bottom="1050" w:left="1406" w:header="480" w:footer="480"/></w:sectPr>'
document = f'<w:document xmlns:w="{W}" xmlns:r="{R}" xmlns:m="{M}"><w:body>' + ''.join(body) + section + '</w:body></w:document>'
header = f'<w:hdr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:sz w:val="18"/><w:color w:val="666666"/></w:rPr><w:t>ĐO SAI LỆCH VỊ TRÍ QUÂN CỜ BẰNG THỊ GIÁC MÁY TÍNH</w:t></w:r></w:p></w:hdr>'
footer = f'<w:ftr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>{run("Trang ")}<w:fldSimple w:instr=" PAGE ">{run("1")}</w:fldSimple></w:p></w:ftr>'
relroot = 'http://schemas.openxmlformats.org/package/2006/relationships'
relations = ''.join(f'<Relationship Id="{rid}" Type="{R}/hyperlink" Target="{escape(url, {chr(34): "&quot;"})}" TargetMode="External"/>' for rid, url in links)
relations += ''.join(f'<Relationship Id="{rid}" Type="{R}/{typ}" Target="{target}"/>' for rid, typ, target in [('rIdStyles','styles','styles.xml'),('rIdHeader','header','header1.xml'),('rIdFooter','footer','footer1.xml')])
content_types = '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
for part, typ in [('document','document.main'),('styles','styles'),('header1','header'),('footer1','footer')]:
    content_types += f'<Override PartName="/word/{part}.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.{typ}+xml"/>'
content_types += '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>'
now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
core = f'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>Phương pháp đo sai lệch vị trí quân cờ</dc:title><dc:language>vi-VN</dc:language><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>'
parts = {
    '[Content_Types].xml': content_types,
    '_rels/.rels': f'<Relationships xmlns="{relroot}"><Relationship Id="rId1" Type="{R}/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
    'word/document.xml': document, 'word/styles.xml': styles,
    'word/header1.xml': header, 'word/footer1.xml': footer,
    'word/_rels/document.xml.rels': f'<Relationships xmlns="{relroot}">{relations}</Relationships>',
    'docProps/core.xml': core,
}
with ZipFile(OUT, 'w', ZIP_DEFLATED) as archive:
    for name, text in parts.items():
        ET.fromstring(text)
        archive.writestr(name, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + text)
with ZipFile(OUT) as archive:
    assert archive.testzip() is None
    parsed = ET.fromstring(archive.read('word/document.xml'))
    assert len(parsed.findall(f'.//{{{W}}}tbl')) == 3
    assert len(parsed.findall(f'.//{{{M}}}oMath')) == 7
    assert len(parsed.findall(f'.//{{{W}}}hyperlink')) == 6
    assert len(parsed.findall(f'.//{{{W}}}br')) == 5
print('Created:', OUT.resolve())
print('Verified: OOXML package, 3 tables, 7 equations, 6 source links, 5 page breaks.')
