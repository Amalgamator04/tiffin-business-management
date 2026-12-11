from decimal import Decimal
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


NAVY = colors.HexColor('#B85C38')
TEAL = colors.HexColor('#D98250')
LIGHT_TEAL = colors.HexColor('#FAF5EF')
TABLE_HEADER = colors.HexColor('#F4E9DE')
MAIN_TEXT = colors.HexColor('#392F2A')
SECONDARY_TEXT = colors.HexColor('#786B63')
BORDER = colors.HexColor('#E8DED4')
WHITE = colors.white

ONES = (
    'Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight',
    'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen',
    'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen',
)
TENS = (
    '', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy',
    'Eighty', 'Ninety',
)


def format_inr(value):
    amount = Decimal(value).quantize(Decimal('0.01'))
    sign = '-' if amount < 0 else ''
    whole, paise = f'{abs(amount):.2f}'.split('.')
    if len(whole) > 3:
        last_three = whole[-3:]
        leading = whole[:-3]
        groups = []
        while leading:
            groups.insert(0, leading[-2:])
            leading = leading[:-2]
        whole = f"{','.join(groups)},{last_three}"
    return f'INR {sign}{whole}.{paise}'


def _under_thousand(number):
    words = []
    if number >= 100:
        hundreds, number = divmod(number, 100)
        words.extend((ONES[hundreds], 'Hundred'))
    if number >= 20:
        tens, unit = divmod(number, 10)
        words.append(TENS[tens])
        if unit:
            words.append(ONES[unit])
    elif number:
        words.append(ONES[number])
    return ' '.join(words)


def _indian_integer_words(number):
    if number == 0:
        return ONES[0]
    words = []
    for divisor, label in ((10000000, 'Crore'), (100000, 'Lakh'), (1000, 'Thousand')):
        if number >= divisor:
            group, number = divmod(number, divisor)
            words.extend((_under_thousand(group), label))
    if number:
        words.append(_under_thousand(number))
    return ' '.join(words)


def amount_in_words(value):
    amount = Decimal(value).quantize(Decimal('0.01'))
    rupees = int(abs(amount))
    paise = int((abs(amount) - rupees) * 100)
    words = f'{_indian_integer_words(rupees)} Rupees'
    if paise:
        words += f' and {_indian_integer_words(paise)} Paise'
    return f'{"Minus " if amount < 0 else ""}{words} Only'


def _font_names():
    candidates = (
        (
            Path('C:/Windows/Fonts/arial.ttf'),
            Path('C:/Windows/Fonts/arialbd.ttf'),
        ),
        (
            Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
            Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
        ),
        (
            Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf'),
            Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf'),
        ),
    )
    registered = set(pdfmetrics.getRegisteredFontNames())
    for regular_path, bold_path in candidates:
        if not regular_path.is_file():
            continue
        regular_name = 'TiffinInvoiceSans'
        bold_name = 'TiffinInvoiceSans-Bold'
        if regular_name not in registered:
            pdfmetrics.registerFont(TTFont(regular_name, str(regular_path)))
        if bold_path.is_file() and bold_name not in registered:
            pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))
        elif bold_name not in registered:
            pdfmetrics.registerFont(TTFont(bold_name, str(regular_path)))
        pdfmetrics.registerFontFamily(
            regular_name,
            normal=regular_name,
            bold=bold_name,
            italic=regular_name,
            boldItalic=bold_name,
        )
        return regular_name, bold_name
    return 'Helvetica', 'Helvetica-Bold'


def _paragraph(text, style):
    safe_text = escape(str(text)).replace('\n', '<br/>')
    return Paragraph(safe_text, style)


def _money_paragraph(value, style):
    return Paragraph(escape(format_inr(value)), style)


def render_bill_pdf(bill, business_settings, financial_summary, items_override=None, customer_override=None):
    regular_font, bold_font = _font_names()
    body = ParagraphStyle(
        'InvoiceBody',
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=MAIN_TEXT,
    )
    body_small = ParagraphStyle(
        'InvoiceBodySmall',
        parent=body,
        fontSize=7.5,
        leading=10,
        textColor=SECONDARY_TEXT,
    )
    section = ParagraphStyle(
        'InvoiceSection',
        parent=body,
        fontName=bold_font,
        fontSize=9,
        leading=12,
        textColor=NAVY,
    )
    table_header = ParagraphStyle(
        'InvoiceTableHeader',
        parent=body,
        fontName=bold_font,
        fontSize=7.5,
        leading=9,
        textColor=NAVY,
    )
    table_cell = ParagraphStyle(
        'InvoiceTableCell',
        parent=body,
        fontSize=8,
        leading=10,
    )
    table_money = ParagraphStyle(
        'InvoiceTableMoney',
        parent=table_cell,
        alignment=TA_RIGHT,
    )
    right_money = ParagraphStyle(
        'InvoiceRightMoney',
        parent=body,
        fontName=bold_font,
        alignment=TA_RIGHT,
    )

    customer = customer_override or bill.customer
    details_left = [
        f'<b>{escape(customer.name)}</b>',
        f'Customer code: {escape(customer.customer_code)}',
        f'Customer UUID: {escape(str(customer.pk))}',
    ]
    if customer.phone_number:
        details_left.append(f'Phone: {escape(customer.phone_number)}')
    if customer.address:
        details_left.append(f'Address: {escape(customer.address).replace(chr(10), "<br/>")}')

    details_right = [
        f'Invoice number: {escape(bill.bill_number)}',
        f'Invoice date: {bill.bill_date:%d %b %Y}',
        f'Billing period: {bill.billing_period_start:%d %b %Y} – {bill.billing_period_end:%d %b %Y}',
        f'Invoice status: {escape(bill.status)} · {escape(financial_summary["payment_status"])}',
    ]
    invoice_details = Table(
        [[
            Paragraph('<b>BILL TO</b><br/>' + '<br/>'.join(details_left), body),
            Paragraph('<b>INVOICE DETAILS</b><br/>' + '<br/>'.join(details_right), body),
        ]],
        colWidths=[255.5, 255.5],
    )
    invoice_details.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), WHITE),
        ('BOX', (0, 0), (-1, -1), 0.7, BORDER),
        ('INNERGRID', (0, 0), (-1, -1), 0.7, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 11),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
    ]))

    items = list(items_override) if items_override is not None else list(
        bill.items.order_by('order_date_snapshot', 'id')
    )
    breakfast_total = sum((item.breakfast_amount_snapshot for item in items), Decimal('0.00'))
    lunch_total = sum((item.lunch_amount_snapshot for item in items), Decimal('0.00'))
    extra_total = sum((item.extra_amount_snapshot for item in items), Decimal('0.00'))
    order_rows = [[
        _paragraph('Date', table_header),
        _paragraph('Description', table_header),
        _paragraph('Breakfast', table_header),
        _paragraph('Lunch', table_header),
        _paragraph('Extra', table_header),
        _paragraph('Daily total', table_header),
    ]]
    for item in items:
        order_rows.append([
            _paragraph(item.order_date_snapshot.strftime('%d %b %Y'), table_cell),
            _paragraph(escape(item.description_snapshot or '—'), table_cell),
            _paragraph('—' if not item.breakfast_amount_snapshot else format_inr(item.breakfast_amount_snapshot), table_money),
            _paragraph('—' if not item.lunch_amount_snapshot else format_inr(item.lunch_amount_snapshot), table_money),
            _paragraph('—' if not item.extra_amount_snapshot else format_inr(item.extra_amount_snapshot), table_money),
            _paragraph(format_inr(item.line_total), table_money),
        ])
    order_table = LongTable(
        order_rows,
        colWidths=[90, 115, 88, 88, 88, 142],
        repeatRows=1,
        splitByRow=1,
        hAlign='LEFT',
    )
    order_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), TABLE_HEADER),
        ('TEXTCOLOR', (0, 0), (-1, 0), NAVY),
        ('LINEBELOW', (0, 0), (-1, 0), 0.8, BORDER),
        ('LINEBELOW', (0, 1), (-1, -1), 0.45, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
    ]))

    category_totals = Table(
        [[
            Paragraph('<b>BREAKFAST TOTAL</b>', body_small),
            _money_paragraph(breakfast_total, right_money),
            Paragraph('<b>LUNCH TOTAL</b>', body_small),
            _money_paragraph(lunch_total, right_money),
            Paragraph('<b>EXTRA TOTAL</b>', body_small),
            _money_paragraph(extra_total, right_money),
        ]],
        colWidths=[74, 95, 65, 95, 62, 120.3],
    )
    category_totals.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), LIGHT_TEAL),
        ('BOX', (0, 0), (-1, -1), 0.7, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 9),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
    ]))
    grand_total = Table(
        [[
            Paragraph('TOTAL BILL AMOUNT', ParagraphStyle(
                'InvoiceGrandTotalLabel',
                parent=body,
                fontName=bold_font,
                textColor=NAVY,
                fontSize=9,
            )),
            Paragraph(escape(format_inr(bill.grand_total)), ParagraphStyle(
                'InvoiceGrandTotalValue',
                parent=body,
                fontName=bold_font,
                textColor=TEAL,
                fontSize=13,
                alignment=TA_RIGHT,
            )),
        ]],
        colWidths=[255.5, 255.5],
    )
    grand_total.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), LIGHT_TEAL),
        ('BOX', (0, 0), (-1, -1), 0.8, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 11),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
    ]))

    payment_rows = [
        [_paragraph('Total bill amount', body), _money_paragraph(bill.grand_total, right_money)],
        [_paragraph('Amount paid / allocated to this bill', body), _money_paragraph(financial_summary['paid_amount'], right_money)],
        [_paragraph('<b>Remaining balance due</b>', body), _money_paragraph(financial_summary['balance_due'], right_money)],
    ]
    payment_table = Table(payment_rows, colWidths=[350, 161.5])
    payment_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.7, BORDER),
        ('LINEBELOW', (0, 0), (-1, -2), 0.45, BORDER),
        ('BACKGROUND', (0, -1), (-1, -1), LIGHT_TEAL),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))

    story = [
        invoice_details,
        Spacer(1, 16),
        Paragraph('DAILY ORDER BREAKDOWN', section),
        Spacer(1, 7),
        order_table,
        Spacer(1, 10),
        category_totals,
        Spacer(1, 7),
        grand_total,
        Spacer(1, 15),
        Paragraph('PAYMENT SUMMARY', section),
        Spacer(1, 6),
        payment_table,
    ]
    previous_outstanding = financial_summary['previous_outstanding']
    if previous_outstanding > 0:
        account_rows = [
            [_paragraph('Previous outstanding (other finalized bills)', body), _money_paragraph(previous_outstanding, right_money)],
            [_paragraph('Current invoice balance due', body), _money_paragraph(financial_summary['balance_due'], right_money)],
            [_paragraph('<b>Total customer dues</b>', body), _money_paragraph(financial_summary['total_customer_dues'], right_money)],
        ]
        account_table = Table(account_rows, colWidths=[350, 161.5])
        account_table.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.7, BORDER),
            ('LINEBELOW', (0, 0), (-1, -2), 0.45, BORDER),
            ('BACKGROUND', (0, -1), (-1, -1), TABLE_HEADER),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        story.extend([
            Spacer(1, 14),
            Paragraph('PREVIOUS OUTSTANDING · ACCOUNT BALANCE INFORMATION', section),
            Spacer(1, 6),
            account_table,
            Spacer(1, 4),
            _paragraph('Previous dues are shown separately and are not added to the current invoice amount.', body_small),
        ])

    story.extend([
        Spacer(1, 14),
        Paragraph(f'<b>Amount in words:</b> {escape(amount_in_words(bill.grand_total))}', body),
    ])
    if business_settings and business_settings.upi_id:
        story.append(_paragraph(f'<b>UPI ID:</b> {business_settings.upi_id}', body))
    if business_settings and business_settings.payment_instructions:
        story.append(_paragraph(business_settings.payment_instructions, body))

    buffer = BytesIO()
    settings_name = (business_settings.business_name if business_settings else '').strip()
    logo_bytes = None
    if business_settings and business_settings.logo:
        with business_settings.logo.open('rb') as logo_file:
            logo_bytes = logo_file.read()

    def draw_header(canvas, document):
        page_width, page_height = A4
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, page_height - 124, page_width, 124, fill=1, stroke=0)
        left_x = 42
        if logo_bytes:
            canvas.drawImage(
                ImageReader(BytesIO(logo_bytes)),
                42,
                page_height - 96,
                width=56,
                height=56,
                preserveAspectRatio=True,
                anchor='c',
                mask='auto',
            )
            left_x = 112

        canvas.setFillColor(WHITE)
        canvas.setFont(bold_font, 16)
        if settings_name:
            canvas.drawString(left_x, page_height - 39, settings_name[:42])
        tagline = (business_settings.tagline if business_settings else '').strip()
        if tagline:
            canvas.setFont(regular_font, 8.5)
            canvas.drawString(left_x, page_height - 55, tagline[:75])

        contact_lines = []
        if business_settings:
            for value in (business_settings.business_address, business_settings.phone_number, business_settings.email):
                if value:
                    contact_lines.append(escape(value).replace('\n', '<br/>'))
        if contact_lines:
            contact_style = ParagraphStyle(
                'InvoiceHeaderContact',
                fontName=regular_font,
                fontSize=7,
                leading=9,
                textColor=WHITE,
            )
            contact = Paragraph('<br/>'.join(contact_lines), contact_style)
            _, contact_height = contact.wrap(292, 48)
            contact.drawOn(canvas, left_x, page_height - 66 - contact_height)

        canvas.setFillColor(WHITE)
        canvas.setFont(bold_font, 15)
        canvas.drawRightString(page_width - 42, page_height - 48, 'BILL / INVOICE')
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.6)
        canvas.line(42, 43, page_width - 42, 43)
        footer_message = (
            business_settings.footer_message.strip()
            if business_settings and business_settings.footer_message
            else 'Thank you for choosing us. We appreciate your business!'
        )
        footer_style = ParagraphStyle(
            'InvoiceFooter',
            fontName=regular_font,
            fontSize=7,
            leading=9,
            textColor=SECONDARY_TEXT,
        )
        footer = Paragraph(escape(footer_message), footer_style)
        footer.wrapOn(canvas, page_width - 120, 25)
        footer.drawOn(canvas, 42, 18)
        canvas.setFont(regular_font, 7)
        canvas.setFillColor(SECONDARY_TEXT)
        canvas.drawRightString(page_width - 42, 21, f'Page {document.page}')
        canvas.restoreState()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=142,
        bottomMargin=56,
        title=f'Invoice {bill.bill_number}',
        author=settings_name or 'Invoice',
        subject=f'Invoice for {customer.name}',
    )
    document.build(story, onFirstPage=draw_header, onLaterPages=draw_header)
    return buffer.getvalue()
