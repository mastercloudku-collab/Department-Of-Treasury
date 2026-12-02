"""Shared SIG letterhead matching the supplied logo and footer reference."""
from functools import lru_cache
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Group, Image, Path as ShapePath
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Paragraph


LOGO_PATH = Path(__file__).parent / 'static' / 'sig-logo-source.jpg'
# Keep the official source bitmap intact; these coordinates define its viewport.
LOGO_SOURCE_SIZE = (728, 504)
LOGO_VIEWPORT = (165, 138, 396, 228)
COMPANY_NAME = 'PT Semen Indonesia (Persero) Tbk.'
COMPANY_INVOICE_ADDRESS = ('Gedung South Quarter, Tower A Lantai 19-20, '
                           'Jl. R.A Kartini Kav. 8, Cilandak Barat, '
                           'Cilandak, Jakarta Selatan 12430,')
COMPANY_ADDRESS = ('South Quarter Tower A Lt. 19-20 Jl. RA Kartini Kav. 8, '
                   'Jakarta Selatan 12430, Indonesia.')
PHONE = '+62 21 5261174-5'
FAX = '+62 21 5261176'
WEBSITE = 'www.sig.id'


@lru_cache(maxsize=1)
def logo_image():
    return ImageReader(str(LOGO_PATH))


def draw_letterhead_logo(document, x, top, width=72):
    """Place the original logo in a tightly cropped, proportionate viewport."""
    crop_x, crop_y, crop_width, crop_height = LOGO_VIEWPORT
    source_width, source_height = LOGO_SOURCE_SIZE
    scale = width / crop_width
    height = crop_height * scale
    document.saveState()
    viewport = document.beginPath()
    viewport.rect(x, top - height, width, height)
    document.clipPath(viewport, stroke=0, fill=0)
    document.drawImage(
        logo_image(), x - crop_x * scale,
        top - (source_height - crop_y) * scale,
        width=source_width * scale, height=source_height * scale,
    )
    document.restoreState()


@lru_cache(maxsize=1)
def logo_drawing():
    """Expose the same artwork to existing ReportLab graphics callers."""
    drawing = Drawing(224, 144)
    # Existing callers flip the SVG coordinate system. Flip the bitmap inside
    # the drawing as well so its raster is upright after that transformation.
    crop_x, crop_y, crop_width, crop_height = LOGO_VIEWPORT
    ratio = 224 / crop_width
    clipping_group = Group()
    clip = ShapePath(isClipPath=1)
    clip.moveTo(0, 0)
    clip.lineTo(224, 0)
    clip.lineTo(224, crop_height * ratio)
    clip.lineTo(0, crop_height * ratio)
    clip.closePath()
    clipping_group.add(clip)
    artwork = Group()
    artwork.transform = (ratio, 0, 0, -ratio, -crop_x * ratio,
                         (LOGO_SOURCE_SIZE[1] - crop_y) * ratio)
    artwork.add(Image(0, 0, *LOGO_SOURCE_SIZE, str(LOGO_PATH)))
    clipping_group.add(artwork)
    drawing.add(clipping_group)
    return drawing


def draw_letterhead_footer(document, page_label, fonts, *, margin=39, right_margin=None):
    """Draw readable contact details and full-width stepped corporate bars."""
    normal, bold = fonts
    page_width = document._pagesize[0]
    document.saveState()
    document.setFillColor(colors.HexColor('#111111'))
    document.setFont(bold, 8.25)
    document.drawString(margin, 48, COMPANY_NAME)
    address = (COMPANY_ADDRESS + '  <b>p.</b> ' + PHONE
               + '  <b>f.</b> ' + FAX + '  <b>' + WEBSITE + '</b>')
    style = ParagraphStyle('SIGFooter', fontName=normal, fontSize=7.725,
                           leading=9.5, textColor=colors.HexColor('#111111'))
    block = Paragraph(address, style)
    right_margin = margin if right_margin is None else right_margin
    _, block_height = block.wrap(page_width - margin - right_margin, 30)
    block.drawOn(document, margin, 43 - block_height)
    document.setFont(normal, 5.6)
    document.drawRightString(page_width - right_margin, 24.5, str(page_label))
    start = 0
    for color, share, bar_height in (
        ('#050505', .57, 18), ('#aaaaaa', .23, 19.5), ('#f10d24', .20, 21.75),
    ):
        document.setFillColor(colors.HexColor(color))
        document.rect(start, 0, page_width * share, bar_height, fill=1, stroke=0)
        start += page_width * share
    document.restoreState()
