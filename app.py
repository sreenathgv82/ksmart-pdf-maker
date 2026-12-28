import datetime
import io
import os
import re
import streamlit as st
from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

MAX_PDF_BYTES = 2 * 1024 * 1024
FINE_PER_VIOLATION = 5000
PLACE = "Thiruvananthapuram"

def format_indian_currency(amount):
    s = str(int(amount))
    if len(s) <= 3:
        return s
    last3, rest = s[-3:], s[:-3]
    parts = []
    while len(rest) > 2:
        parts.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        parts.append(rest)
    return ",".join(reversed(parts)) + "," + last3

def parse_filename(filename):
    name = os.path.splitext(os.path.basename(filename))[0]
    parts = name.split("_", 3)
    if len(parts) == 4 and parts[0].isdigit():
        m = re.search(r"\d+", parts[2])
        viol_count = int(m.group()) if m else 0
        return int(parts[0]), parts[1].strip(), viol_count, parts[3].strip()
    m = re.match(r"^(\d+)", name)
    return (int(m.group(1)) if m else 9999), "", 0, name

def compress_image(uploaded_file, max_dim, jpeg_quality):
    uploaded_file.seek(0)
    img = Image.open(uploaded_file)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
    buf.seek(0)
    return buf, img.size

def draw_cover_page(c, page_w, page_h, total_violations, complainant_name):
    margin_x = 50
    usable_w = page_w - (2 * margin_x)
    y = page_h - 60

    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "Body", parent=styles["Normal"], fontName="Times-Roman",
        fontSize=12, leading=18, alignment=4, spaceAfter=10,
    )

    c.setFont("Times-Bold", 14)
    title = "COMPLAINT"
    title_w = c.stringWidth(title, "Times-Bold", 14)
    c.drawCentredString(page_w / 2, y, title)
    c.line((page_w - title_w) / 2, y - 3, (page_w + title_w) / 2, y - 3)
    y -= 35

    fine_str = format_indian_currency(total_violations * FINE_PER_VIOLATION)
    today_str = datetime.datetime.now().strftime("%d-%m-%Y")

    paragraphs = [
        "&nbsp;&nbsp;&nbsp;&nbsp;As per GO(Rt) No.639/2023/LSGD dated 17/03/2023, wherein Government had issued guidelines for the Advertisement/banners in Kerala. Accordingly, PVC flex boards and advertisements are banned in Kerala.",
        "&nbsp;&nbsp;&nbsp;&nbsp;Subsequently, as per Government Circular No.WM3/481/2024-LSGD-Part dated 13/02/2025, “All Local Bodies shall ensure the QR code based verification of the certificate issued by State Pollution Control Board on advertising boards to ensure their authenticity.”",
        "&nbsp;&nbsp;&nbsp;&nbsp;As per the Interim order dated 18/12/2024 in WP(c) 22750/2018, the Hon’ble High Court had directed that all boards in violation of existing law should be removed by imposing fine @ Rs.5000/- per board and also registration of FIR.",
        "&nbsp;&nbsp;&nbsp;&nbsp;As per Government Circular No.262/2022/LSGD dated 07/01/2025, failure in the removal of illegal hoardings, flexes, festoons etc will lead to recovery of fine from Secretary of respective Local Self Governing Body.",
        "&nbsp;&nbsp;&nbsp;&nbsp;In spite of repeated Government orders and Court orders, Flex boards/Banners/Festoons/Arches etc have been placed rampantly in various parts of Thiruvananthapuram city and it causes a genuine safety hazard for pedestrians and motorists.",
        "&nbsp;&nbsp;&nbsp;&nbsp;Photograph, with location tag, of some of the illegal placing of Flex and Arches are attached in the complaint.",
        f"&nbsp;&nbsp;&nbsp;&nbsp;{total_violations} violations amounting to penalty of Rs.{fine_str}/- are noted in this complaint. These amount are to be recovered in accordance with the rule of law.",
        "&nbsp;&nbsp;&nbsp;&nbsp;Kindly do the needful for the imposition of prescribed penalty/fine from the defaulters and also address Police for filing FIR, as prescribed by Court.",
    ]

    for text in paragraphs:
        p = Paragraph(text, body_style)
        _, h = p.wrap(usable_w, page_h)
        p.drawOn(c, margin_x, y - h)
        y -= h + 8

    y -= 45
    c.setFont("Times-Roman", 12)
    c.drawString(margin_x, y, PLACE)
    c.drawString(margin_x, y - 20, today_str)
    c.drawRightString(page_w - margin_x, y, complainant_name.strip())

def build_pdf_bytes(files, slots, complainant_name):
    items = []
    for f in files:
        serial, area, viol_count, loc = parse_filename(f.name)
        items.append((serial, area, viol_count, loc, f))
    items.sort(key=lambda x: x[0])
    total_violations = sum(x[2] for x in items)

    # Extract ward name from the first sorted photo for the default PDF filename
    ward_name = next((x[1] for x in items if x[1]), "complaint")
    # Make it lowercase and safe for filenames (e.g. "Palayam" -> "palayam")
    safe_ward = re.sub(r"[^a-zA-Z0-9]+", "_", ward_name.strip().lower()).strip("_")

    last_bytes = None
    for max_dim, quality in [(1400, 75), (1200, 65), (1000, 55), (850, 45), (720, 35)]:
        pdf_buf = io.BytesIO()
        c = canvas.Canvas(pdf_buf, pagesize=A4)
        page_w, page_h = A4
        draw_cover_page(c, page_w, page_h, total_violations, complainant_name)

        margin, caption_h, gap = 30, 22, 20
        usable_h = page_h - (2 * margin) - (gap * (slots - 1))
        slot_h = usable_h / slots
        slot_w = page_w - (2 * margin)

        for i, (serial, area, violations, loc, f_obj) in enumerate(items):
            slot_index = i % slots
            if slot_index == 0:
                c.showPage()
            top_y = page_h - margin - slot_index * (slot_h + gap)

            # Caption WITHOUT ward name
            caption = f"{serial}. {loc}" + (f" - {violations} violation(s)" if violations else "")
            c.setFont("Helvetica-Bold", 11)
            c.drawString(margin, top_y - 14, caption)

            img_buf, (iw, ih) = compress_image(f_obj, max_dim, quality)
            scale = min(slot_w / iw, (slot_h - caption_h) / ih)
            draw_w, draw_h = iw * scale, ih * scale
            c.drawImage(ImageReader(img_buf), margin + (slot_w - draw_w) / 2, top_y - caption_h - draw_h, width=draw_w, height=draw_h)

        c.save()
        last_bytes = pdf_buf.getvalue()
        if len(last_bytes) <= MAX_PDF_BYTES:
            return last_bytes, total_violations, len(last_bytes), True, safe_ward

    return last_bytes, total_violations, len(last_bytes), False, safe_ward

st.set_page_config(page_title="K-Smart Complaint PDF Maker", page_icon="📄")
st.title("K-Smart Complaint PDF Maker")
st.write("Enter the complainant name and upload renamed geo-tagged photos (`1_Area_3_Location.jpg`). Automatically inserts today's date, calculates fine @ Rs.5,000/violation (no signature), and compresses PDF under 2 MB.")

complainant_name = st.text_input(
    "Complainant Name",
    value="",
    placeholder="Enter complainant name (e.g., Sreenath G V)",
    key="complainant_name",
).strip()

uploaded_files = st.file_uploader(
    "Select renamed photos",
    type=None,                     # Avoids Android Chrome MIME-type rejections from Downloads
    accept_multiple_files=True,
    key="ksmart_photo_uploader",
)

# Keep only valid image files safely in Python
valid_exts = (".jpg", ".jpeg", ".png", ".webp")
image_files = [
    f for f in (uploaded_files or [])
    if os.path.splitext(f.name)[1].lower() in valid_exts
]

if uploaded_files:
    skipped = len(uploaded_files) - len(image_files)
    st.info(f"Uploaded {len(image_files)} image(s): " + ", ".join(f.name for f in image_files))
    if skipped > 0:
        st.warning(f"Skipped {skipped} non-image file(s).")

photos_per_page = st.radio("Photos per page", [2, 1], horizontal=True)

if st.button("Generate Complaint PDF", type="primary"):
    if not complainant_name:
        st.warning("Please enter the complainant name.")
    elif not image_files:
        st.warning("Please upload at least one image file.")
    else:
        with st.spinner("Compressing photos and building PDF..."):
            pdf_bytes, total_v, size_bytes, under_limit, safe_ward = build_pdf_bytes(image_files, photos_per_page, complainant_name)
            fine_str = format_indian_currency(total_v * FINE_PER_VIOLATION)
            today_compact = datetime.datetime.now().strftime("%Y%m%d")
            pdf_filename = f"{today_compact}_{safe_ward}.pdf"

            st.success(f"Done! {total_v} violation(s) | Fine: Rs.{fine_str}/- | File size: {size_bytes / 1024:.1f} KB")
            if not under_limit:
                st.warning("PDF is slightly above 2 MB. Try uploading fewer photos.")
            st.download_button(
                label=f"Download {pdf_filename}",
                data=pdf_bytes,
                file_name=pdf_filename,
                mime="application/pdf",
            )
