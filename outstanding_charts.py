"""Vector charts for the Outstanding >136 PDF, using the web report payload."""
from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Rect, String
from reportlab.lib import colors


PALETTE = ['#75a99b', '#b4bd77', '#d7af61', '#c98253', '#93485d']


def create_outstanding_charts(data, width):
    drawing = Drawing(width, 418)
    ink, muted, grid = '#244b3e', '#74877e', '#e5ece7'

    def text(parent, x, y, value, size=8, color=ink, anchor='start'):
        parent.add(String(x, y, value, fontName='Helvetica', fontSize=size,
                          fillColor=colors.HexColor(color), textAnchor=anchor))

    def line(parent, x1, y1, x2, y2, color=grid, stroke=0.5):
        parent.add(Line(x1, y1, x2, y2, strokeColor=colors.HexColor(color), strokeWidth=stroke))

    def amount(raw):
        return float(raw) / 1e9

    def label(value):
        return f'{value:,.3f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')

    def bounds(values):
        low, high = min([0] + values), max([0] + values)
        if low == high:
            high = low + 1
        return low, high

    text(drawing, 0, 405, 'Tren outstanding >136 hari - IDR miliar', 10)
    left, right, bottom, top = 58, width - 24, 282, 387
    low, high = bounds([amount(row['value']) for row in data['trend'] if row['value'] is not None])
    y = lambda value: bottom + (value - low) / (high - low) * (top - bottom)
    x = lambda index: left + index / max(1, len(data['trend']) - 1) * (right - left)
    for index in range(5):
        value = low + (high - low) * index / 4
        line(drawing, left, y(value), right, y(value))
        text(drawing, left - 8, y(value) - 3, label(value), 7, muted, 'end')
    previous = None
    for index, row in enumerate(data['trend']):
        text(drawing, x(index), bottom - 15, row['label'], 7, muted, 'middle')
        if row['value'] is None:
            text(drawing, x(index), bottom + 6, '-', 9, muted, 'middle')
            previous = None
            continue
        point = (x(index), y(amount(row['value'])))
        if previous:
            line(drawing, *previous, *point, '#217765', 1.5)
        drawing.add(Circle(*point, 3, fillColor=colors.HexColor('#217765'), strokeColor=None))
        previous = point

    def horizontal(items, chart_width, heading, palette):
        result = Group()
        text(result, 0, 236, heading, 10)
        label_width, value_width, step = chart_width * .34, 48, 19
        low, high = bounds([sum(min(0, value) for value in row[1]) for row in items]
                           + [sum(max(0, value) for value in row[1]) for row in items])
        x_value = lambda value: label_width + (value - low) / (high - low) * (chart_width - label_width - value_width)
        for tick in range(3):
            value = low + (high - low) * tick / 2
            line(result, x_value(value), 28, x_value(value), 216)
            text(result, x_value(value), 13, label(value), 6.5, muted, 'middle')
        line(result, x_value(0), 28, x_value(0), 216, '#a6b6ad')
        for index, (name, values) in enumerate(items):
            y_row = 201 - index * step
            text(result, label_width - 7, y_row + 3, name[:23] + ('...' if len(name) > 23 else ''), 7, ink, 'end')
            positive = negative = 0
            for part, value in enumerate(values):
                start = negative if value < 0 else positive
                if value < 0:
                    negative += value
                else:
                    positive += value
                result.add(Rect(min(x_value(start), x_value(start + value)), y_row,
                                abs(x_value(start + value) - x_value(start)), 11,
                                fillColor=colors.HexColor(palette[part % len(palette)]), strokeColor=None))
            text(result, chart_width, y_row + 3, label(sum(values)), 7, ink, 'end')
        return result

    ranked = sorted(data['groups'], key=lambda row: (-amount(row['outstanding']), row['name'].casefold()))[:10]
    ranking = horizontal([(row['name'], [amount(row['amounts']['136_365']), amount(row['amounts']['over_365'])])
                          for row in ranked], width * .54, '10 Group terbesar - IDR miliar', PALETTE[3:])
    drawing.add(ranking)
    composition = horizontal([(row['label'], [amount(item['value']) if part == index else 0
                                              for part, item in enumerate(data['aging'])])
                              for index, row in enumerate(data['aging'])], width * .41,
                             'Saldo per kelompok umur', PALETTE)
    composition.translate(width * .59, 0)
    drawing.add(composition)
    text(drawing, 0, 0, '136-365 hari: oranye | >365 hari: merah tua. Nilai negatif berada di kiri nol.', 7, muted)
    return drawing
