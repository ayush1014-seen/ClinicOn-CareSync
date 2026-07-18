import textwrap
import unicodedata
from io import BytesIO

A4_WIDTH = 595
A4_HEIGHT = 842
MARGIN = 42


class SimplePDF:
    def __init__(self, title='ClinicOn CareSync Document'):
        self.title = title
        self.pages = []
        self.current_page = []
        self.new_page()

    def new_page(self):
        if self.current_page:
            self.pages.append('\n'.join(self.current_page).encode('latin-1', 'replace'))
        self.current_page = []

    def _escape(self, value):
        text = '' if value is None else str(value)
        text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
        text = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        return text

    def _rgb(self, color):
        return ' '.join(f'{max(0, min(channel, 255)) / 255:.3f}' for channel in color)

    def text(self, x, y, text, size=12, font='F1', color=(22, 50, 79)):
        escaped = self._escape(text)
        self.current_page.append(
            f"BT /{font} {size} Tf {self._rgb(color)} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET"
        )

    def line(self, x1, y1, x2, y2, color=(217, 228, 239), width=1):
        self.current_page.append(
            f"q {width:.2f} w {self._rgb(color)} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def rect(self, x, y, width, height, fill=None, stroke=None, line_width=1):
        parts = ['q']
        if fill is not None:
            parts.append(f"{self._rgb(fill)} rg")
        if stroke is not None:
            parts.append(f"{self._rgb(stroke)} RG")
            parts.append(f"{line_width:.2f} w")
        parts.append(f"{x:.2f} {y:.2f} {width:.2f} {height:.2f} re")
        if fill is not None and stroke is not None:
            parts.append('B')
        elif fill is not None:
            parts.append('f')
        else:
            parts.append('S')
        parts.append('Q')
        self.current_page.append(' '.join(parts))

    def finalize(self):
        if self.current_page:
            self.pages.append('\n'.join(self.current_page).encode('latin-1', 'replace'))
            self.current_page = []

        objects = [None]

        def add(obj):
            objects.append(obj)
            return len(objects) - 1

        pages_id = add(None)
        font_regular_id = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
        font_bold_id = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>')
        font_italic_id = add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>')
        page_ids = []

        for content in self.pages:
            stream = b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"
            content_id = add(stream)
            page_id = add(
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {A4_WIDTH} {A4_HEIGHT}] "
                f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R /F3 {font_italic_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            )
            page_ids.append(page_id)

        objects[pages_id] = f"<< /Type /Pages /Kids [{' '.join(f'{page_id} 0 R' for page_id in page_ids)}] /Count {len(page_ids)} >>"
        catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
        info_id = add(f"<< /Title ({self._escape(self.title)}) /Producer (ClinicOn CareSync) >>")

        buffer = BytesIO()
        buffer.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        offsets = [0]
        for index in range(1, len(objects)):
            offsets.append(buffer.tell())
            buffer.write(f'{index} 0 obj\n'.encode('ascii'))
            obj = objects[index]
            if isinstance(obj, bytes):
                buffer.write(obj)
            else:
                buffer.write(obj.encode('latin-1', 'replace'))
            buffer.write(b'\nendobj\n')

        xref_position = buffer.tell()
        buffer.write(f'xref\n0 {len(objects)}\n'.encode('ascii'))
        buffer.write(b'0000000000 65535 f \n')
        for offset in offsets[1:]:
            buffer.write(f'{offset:010d} 00000 n \n'.encode('ascii'))

        buffer.write(
            f'trailer\n<< /Size {len(objects)} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\nstartxref\n{xref_position}\n%%EOF'.encode('ascii')
        )
        return buffer.getvalue()


def _wrap(text, width, size):
    cleaned = (text or '').strip() or '-'
    chars = max(12, int(width / max(size * 0.52, 1)))
    lines = textwrap.wrap(cleaned, width=chars, break_long_words=True, replace_whitespace=False)
    return lines or ['-']


def _draw_wrapped_text(pdf, x, y, width, text, size=11, font='F1', color=(86, 110, 132), line_gap=4):
    lines = _wrap(text, width, size)
    cursor = y
    line_height = size + line_gap
    for line in lines:
        pdf.text(x, cursor, line, size=size, font=font, color=color)
        cursor -= line_height
    return cursor


def _draw_labeled_box(pdf, x, y, width, height, label, lines, fill=(248, 251, 253), stroke=(217, 228, 239)):
    pdf.rect(x, y - height, width, height, fill=fill, stroke=stroke)
    pdf.text(x + 16, y - 20, label, size=9, font='F2', color=(96, 116, 138))
    cursor = y - 42
    for line in lines:
        cursor = _draw_wrapped_text(pdf, x + 16, cursor, width - 32, line, size=11, font='F1', color=(22, 50, 79), line_gap=3)
    return y - height - 14


def _draw_table_header(pdf, x, y, widths, labels):
    total_width = sum(widths)
    pdf.rect(x, y - 26, total_width, 26, fill=(232, 248, 254), stroke=(217, 228, 239))
    cursor_x = x
    for index, label in enumerate(labels):
        pdf.text(cursor_x + 8, y - 17, label, size=8, font='F2', color=(16, 44, 79))
        cursor_x += widths[index]
        if index < len(widths) - 1:
            pdf.line(cursor_x, y, cursor_x, y - 26, color=(217, 228, 239))
    return y - 30


def _draw_table_row(pdf, x, y, widths, values, min_height=28):
    cell_lines = []
    max_lines = 1
    for width, value in zip(widths, values):
        wrapped = _wrap(value, width - 16, 10)
        cell_lines.append(wrapped)
        max_lines = max(max_lines, len(wrapped))
    row_height = max(min_height, 16 + max_lines * 14)
    pdf.rect(x, y - row_height, sum(widths), row_height, fill=(255, 255, 255), stroke=(217, 228, 239))
    cursor_x = x
    for index, width in enumerate(widths):
        text_y = y - 16
        for line in cell_lines[index]:
            pdf.text(cursor_x + 8, text_y, line, size=10, font='F1', color=(22, 50, 79))
            text_y -= 12
        cursor_x += width
        if index < len(widths) - 1:
            pdf.line(cursor_x, y, cursor_x, y - row_height, color=(217, 228, 239))
    return y - row_height - 2


def _draw_footer(pdf, hospital_name):
    pdf.line(MARGIN, 48, A4_WIDTH - MARGIN, 48, color=(217, 228, 239))
    pdf.text(MARGIN, 32, hospital_name, size=9, font='F2', color=(22, 50, 79))
    pdf.text(A4_WIDTH - 220, 32, 'Generated by ClinicOn CareSync', size=9, font='F1', color=(96, 116, 138))


def build_prescription_pdf(hospital_profile, prescription):
    pdf = SimplePDF(title=f"Prescription {prescription.id}")
    pdf.rect(0, A4_HEIGHT, A4_WIDTH, 112, fill=(16, 52, 102))
    pdf.text(MARGIN, A4_HEIGHT - 34, hospital_profile['name'], size=12, font='F2', color=(255, 255, 255))
    pdf.text(MARGIN, A4_HEIGHT - 64, f'Prescription #{prescription.id}', size=24, font='F2', color=(255, 255, 255))
    pdf.text(MARGIN, A4_HEIGHT - 86, f"Issued on {prescription.issued_date.strftime('%d %b %Y')}", size=10, font='F1', color=(222, 236, 248))

    y = A4_HEIGHT - 132
    box_height = 94
    left_lines = [
        prescription.patient.user.username,
        prescription.patient.user.email,
        prescription.patient.user.phone,
    ]
    right_lines = [
        prescription.doctor.user.username,
        f"{prescription.doctor.department.name} | {prescription.doctor.specialization}",
        hospital_profile['address'],
    ]
    y = _draw_labeled_box(pdf, MARGIN, y, 248, box_height, 'Patient', left_lines)
    _draw_labeled_box(pdf, A4_WIDTH - MARGIN - 248, A4_HEIGHT - 132, 248, box_height, 'Consultant', right_lines)

    note_top = y
    diagnosis = getattr(getattr(prescription, 'record', None), 'diagnosis', '') or 'Diagnosis not recorded'
    note_lines = [
        f'Diagnosis: {diagnosis}',
        f"Doctor note: {prescription.notes or 'Follow the medicines exactly as prescribed.'}",
    ]
    y = _draw_labeled_box(pdf, MARGIN, note_top, A4_WIDTH - (MARGIN * 2), 88, 'Clinical Note', note_lines)

    pdf.text(MARGIN, y - 4, 'Medicine Plan', size=13, font='F2', color=(16, 44, 79))
    y -= 18
    widths = [130, 80, 110, 70, A4_WIDTH - (MARGIN * 2) - 390]
    y = _draw_table_header(pdf, MARGIN, y, widths, ['Medicine', 'Dosage', 'Frequency', 'Duration', 'Instructions'])
    items = getattr(prescription, 'medication_items', []) or []
    if not items:
        y = _draw_table_row(pdf, MARGIN, y, widths, ['-', '-', '-', '-', 'No medicine items added'])
    else:
        for item in items:
            if y < 110:
                _draw_footer(pdf, hospital_profile['name'])
                pdf.new_page()
                pdf.rect(0, A4_HEIGHT, A4_WIDTH, 82, fill=(16, 52, 102))
                pdf.text(MARGIN, A4_HEIGHT - 34, hospital_profile['name'], size=12, font='F2', color=(255, 255, 255))
                pdf.text(MARGIN, A4_HEIGHT - 58, f'Prescription #{prescription.id}', size=18, font='F2', color=(255, 255, 255))
                y = A4_HEIGHT - 112
                y = _draw_table_header(pdf, MARGIN, y, widths, ['Medicine', 'Dosage', 'Frequency', 'Duration', 'Instructions'])
            y = _draw_table_row(
                pdf,
                MARGIN,
                y,
                widths,
                [
                    item.medicine_name,
                    item.dosage,
                    item.frequency,
                    f"{item.duration_days} day(s)",
                    item.instructions or 'Take as directed by the doctor.',
                ],
            )

    _draw_footer(pdf, hospital_profile['name'])
    return pdf.finalize()


def build_invoice_pdf(hospital_profile, invoice, payments, total_paid, balance):
    pdf = SimplePDF(title=f"Invoice {invoice.id}")
    pdf.rect(0, A4_HEIGHT, A4_WIDTH, 112, fill=(11, 45, 78))
    pdf.text(MARGIN, A4_HEIGHT - 34, hospital_profile['name'], size=12, font='F2', color=(255, 255, 255))
    pdf.text(MARGIN, A4_HEIGHT - 64, f'Invoice #{invoice.id}', size=24, font='F2', color=(255, 255, 255))
    pdf.text(MARGIN, A4_HEIGHT - 86, f"Generated on {invoice.created_at.strftime('%d %b %Y, %I:%M %p')}", size=10, font='F1', color=(222, 236, 248))

    y = A4_HEIGHT - 132
    billed_lines = [
        invoice.patient.user.username,
        invoice.patient.user.email,
        invoice.patient.user.phone,
    ]
    if invoice.appointment_id:
        visit_lines = [
            invoice.appointment.doctor.user.username,
            invoice.appointment.doctor.department.name,
            invoice.appointment.scheduled_at.strftime('%d %b %Y, %I:%M %p'),
        ]
    else:
        visit_lines = ['Standalone hospital billing entry']
    y = _draw_labeled_box(pdf, MARGIN, y, 248, 94, 'Billed To', billed_lines)
    _draw_labeled_box(pdf, A4_WIDTH - MARGIN - 248, A4_HEIGHT - 132, 248, 94, 'Visit Reference', visit_lines)

    card_y = y - 8
    amount_width = (A4_WIDTH - (MARGIN * 2) - 24) / 3
    amounts = [
        ('Total Amount', f'INR {invoice.total_amount}'),
        ('Paid', f'INR {total_paid}'),
        ('Balance', f'INR {balance}'),
    ]
    cursor_x = MARGIN
    for label, value in amounts:
        pdf.rect(cursor_x, card_y, amount_width, 72, fill=(16, 52, 102), stroke=(16, 52, 102))
        pdf.text(cursor_x + 14, card_y - 20, label, size=9, font='F2', color=(230, 242, 250))
        pdf.text(cursor_x + 14, card_y - 50, value, size=18, font='F2', color=(255, 255, 255))
        cursor_x += amount_width + 12
    y = card_y - 88

    y = _draw_labeled_box(pdf, MARGIN, y, A4_WIDTH - (MARGIN * 2), 60, 'Invoice Status', [invoice.status.title()])
    pdf.text(MARGIN, y - 4, 'Payment History', size=13, font='F2', color=(16, 44, 79))
    y -= 18
    widths = [82, 92, 140, A4_WIDTH - (MARGIN * 2) - 314]
    y = _draw_table_header(pdf, MARGIN, y, widths, ['Amount', 'Method', 'Reference', 'Paid At'])
    if not payments:
        y = _draw_table_row(pdf, MARGIN, y, widths, ['-', '-', '-', 'No payment record has been added yet.'])
    else:
        for payment in payments:
            if y < 110:
                _draw_footer(pdf, hospital_profile['name'])
                pdf.new_page()
                pdf.rect(0, A4_HEIGHT, A4_WIDTH, 82, fill=(11, 45, 78))
                pdf.text(MARGIN, A4_HEIGHT - 34, hospital_profile['name'], size=12, font='F2', color=(255, 255, 255))
                pdf.text(MARGIN, A4_HEIGHT - 58, f'Invoice #{invoice.id}', size=18, font='F2', color=(255, 255, 255))
                y = A4_HEIGHT - 112
                y = _draw_table_header(pdf, MARGIN, y, widths, ['Amount', 'Method', 'Reference', 'Paid At'])
            y = _draw_table_row(
                pdf,
                MARGIN,
                y,
                widths,
                [
                    f'INR {payment.amount}',
                    payment.method.title(),
                    payment.reference_no,
                    payment.paid_at.strftime('%d %b %Y, %I:%M %p'),
                ],
            )

    _draw_footer(pdf, hospital_profile['name'])
    return pdf.finalize()
