"""Formula-based Excel export of the DS receivables trend and its source ledger."""
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.properties import CalcProperties

from ds_trend_report import month_index, period_at


def trend_workbook(view):
    book = Workbook()
    book.calculation = CalcProperties(calcId=191029, fullCalcOnLoad=True, forceFullCalc=True)
    sheet = book.active
    sheet.title = 'Dashboard Laporan DS'
    ledger = book.create_sheet('Sumber Bulanan')
    anchor_sheet = book.create_sheet('Saldo Acuan')
    anchor = view['anchor']
    manual_mode = view.get('source_mode') == 'manual'
    info = [('Sumber', 'Pengisian Manual Laporan DS' if manual_mode else 'FBL5N OPEN ITEM'), ('Periode saldo akhir', anchor['period'] if anchor else ''),
            ('Saldo akhir (IDR)', anchor['amount'] if anchor else None),
            ('Tanggal snapshot', anchor['date'] if anchor else ''),
            ('Kolom tanggal snapshot', anchor['date_column'] if anchor else ''),
            ('Beginning Balance bulanan', 'Nilai dari Pengisian Manual Laporan DS.' if manual_mode else 'Ending Balance bulan sebelumnya; saldo acuan awal berasal dari snapshot FBL5N OPEN ITEM.'),
            ('Payment & Clearing', 'AB + DZ + DA, kebalikan tanda Amount in local currency'),
            ('New Invoice', 'RV, sesuai tanda Amount in local currency'),
            ('Tanggal arus bulanan', 'Nilai yang disimpan pada Pengisian Manual Laporan DS.' if manual_mode else 'Tanggal Penarikan SAP pada FBL5N ALL ITEM'),
            ('Periode pembanding', f"{view['period']} dibanding {view['periods'][0]} (bulan yang sama tahun lalu)"),
            ('MoM', 'Selisih bulan ini dan bulan lalu ditampilkan dalam miliar rupiah dan rupiah penuh.'),
            ('YoY', 'Selisih bulan ini dan bulan yang sama tahun lalu ditampilkan dalam miliar rupiah dan rupiah penuh.'),
            ('YTD Payment & Clearing', 'Selisih nilai ditampilkan dalam miliar rupiah dan rupiah penuh.'),
            ('YTD New Invoice', 'Selisih nilai ditampilkan dalam miliar rupiah dan rupiah penuh.'),
            ('Data kosong', 'Bulan tanpa data tidak dianggap nol; YTD parsial tidak dibandingkan.')]
    for row in info:
        anchor_sheet.append(row)
        for cell in anchor_sheet[anchor_sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    anchor_sheet.column_dimensions['A'].width = 30
    anchor_sheet.column_dimensions['B'].width = 90
    anchor_sheet['B3'].number_format = '#,##0.00;[Red](#,##0.00);0.00'
    ledger.append(['Periode', 'Baris sumber', 'Payment & Clearing (IDR)', 'New Invoice (IDR)',
                   'Beginning Balance (IDR)', 'Balance After (IDR)', 'Ending Balance (IDR)'])
    periods = sorted(view['ledger'])
    row_map = {key: index for index, key in enumerate(periods, 2)}
    for key, number in row_map.items():
        values = view['ledger'][key]
        ledger.append([key, values['count'], values['payment'], values['invoice'],
                       values.get('beginning') if manual_mode else None,
                       values.get('after') if manual_mode else None,
                       values.get('ending') if manual_mode else None])
        if anchor and not manual_mode:
            position = month_index(key)
            anchor_position = month_index(anchor['period'])
            if position == anchor_position:
                ledger.cell(number, 7, "='Saldo Acuan'!B3")
            elif position < anchor_position and values['ending'] is not None:
                next_row = row_map[period_at(position + 1)]
                ledger.cell(number, 7, f'=G{next_row}+C{next_row}-D{next_row}')
            if values['beginning'] is not None:
                if position <= anchor_position:
                    ledger.cell(number, 5, f'=G{number}+C{number}-D{number}')
                else:
                    previous_row = row_map[period_at(position - 1)]
                    ledger.cell(number, 5, f'=G{previous_row}')
            if values['after'] is not None:
                ledger.cell(number, 6, f'=E{number}-C{number}')
            if position > anchor_position and values['ending'] is not None:
                ledger.cell(number, 7, f'=F{number}+D{number}')
    sheet.merge_cells('A1:L1')
    sheet['A1'] = f"TREND AR DIRECT SELLING per {view['as_of']}"
    sheet.merge_cells('A2:L2')
    sheet['A2'] = view['unit_label']
    sheet['N1'] = 'Pembagi satuan'
    sheet['N2'] = view['divisor']
    sheet['N4'] = 'Cakupan YTD lengkap'
    sheet['N5'] = view['ytd'][0]['complete']
    sheet['N6'] = view['ytd'][1]['complete']
    sheet.column_dimensions['N'].hidden = True
    for column, value in enumerate(['DESCRIPTION', *view['period_labels'],
                                     f"TOTAL {view['year'] - 1}\nup to {view['month_label']} {view['year'] - 1}\n{view['ytd'][0]['covered']}/{view['month']} bulan tersedia",
                                     f"TOTAL {view['year']}\nup to {view['month_label']} {view['year']}\n{view['ytd'][1]['covered']}/{view['month']} bulan tersedia"] , 1):
        sheet.cell(4, column, value)
        sheet.merge_cells(start_row=4, start_column=column, end_row=5, end_column=column)
    for column, label in ((7, 'MoM'), (9, 'YoY'), (11, 'YTD')):
        sheet.cell(4, column, label)
        sheet.merge_cells(start_row=4, start_column=column, end_row=4, end_column=column + 1)
        sheet.cell(5, column, 'Persen')
        sheet.cell(5, column + 1, 'Nilai (miliar Rp)')
    source_columns = {'beginning': 'E', 'payment': 'C', 'after': 'F', 'invoice': 'D', 'ending': 'G'}
    for number, row in enumerate(view['rows'], 6):
        sheet.cell(number, 1, row['label'])
        for column, key, value in zip(range(2, 5), view['periods'], row['values']):
            if value is not None:
                sheet.cell(number, column, f"='Sumber Bulanan'!{source_columns[row['key']]}{row_map[key]}/$N$2")
        if row['key'] in ('payment', 'invoice'):
            for column, ytd in zip((5, 6), view['ytd']):
                if ytd[row['key']] is not None:
                    ytd_year = ytd['year']
                    cells = ','.join(f"'Sumber Bulanan'!{source_columns[row['key']]}{row_map[period_at(ytd_year * 12 + month - 1)]}"
                                     for month in range(1, view['month'] + 1))
                    sheet.cell(number, column, f'=SUM({cells})/$N$2')
        for pair, left, right, comparison in zip((7, 9, 11), (f'D{number}', f'D{number}', f'F{number}'),
                                                (f'C{number}', f'B{number}', f'E{number}'), row['comparisons']):
            if not comparison['applicable']:
                continue
            guard = f'COUNT({left},{right})=2'
            if pair == 11:
                guard = f'AND($N$5,$N$6,{guard})'
            sheet.cell(number, pair, f'=IF(AND({guard},{right}<>0),{left}/{right}-1,"")')
            sheet.cell(number, pair + 1, f'=IF({guard},({left}-{right})*$N$2/1000000000,"")')
    for number, text in enumerate([
        'ACUAN DAN RUMUS',
        f"YoY: {view['period_labels'][2]} dibanding {view['period_labels'][0]} (bulan yang sama tahun lalu).",
        'Kolom perbandingan menampilkan persentase perubahan dan selisih dalam miliar rupiah.',
        'Beginning Balance berasal dari Ending Balance sebelumnya, data manual, atau snapshot FBL5N OPEN ITEM.',
        'Sumber Bulanan berisi nominal IDR; lembar laporan membagi nominal sesuai satuan terpilih.',
        'Sel kosong berarti data belum tersedia. Rumus dihitung ulang saat file dibuka di Excel.',
        'Total YTD dengan bulan belum lengkap adalah total sementara; perbandingan YTD dikosongkan sampai kedua tahun lengkap.'
    ], 13):
        sheet.merge_cells(start_row=number, start_column=1, end_row=number, end_column=12)
        sheet.cell(number, 1, text)
        sheet.cell(number, 1).alignment = Alignment(wrap_text=True, vertical='center')
        sheet.row_dimensions[number].height = 28
    for row in sheet.iter_rows(min_row=4, max_row=10, max_col=12):
        for cell in row:
            header = cell.row <= 5
            ending = cell.row == 10
            color = '44504B' if header else 'FFF0A5' if ending else 'F0F4F1' if cell.row == 8 else 'FFFFFF'
            cell.fill = PatternFill('solid', fgColor=color)
            cell.font = Font(name='Arial', size=10, bold=header or ending, color='FFFFFF' if header else '224B3B')
            cell.border = Border(left=Side(style='thin', color='CBD6CF'), bottom=Side(style='thin', color='CBD6CF'))
            cell.alignment = Alignment(horizontal='center' if header else 'left' if cell.column == 1 else 'right', vertical='center', wrap_text=header)
            if not header and cell.column > 1:
                cell.number_format = '#,##0.00;[Red](#,##0.00);0.00'
            if not header and cell.column in (7, 9, 11):
                cell.number_format = '0%;[Red](0%);0%'
            if cell.row in (7, 9) and cell.column in (5, 6) and not view['ytd'][cell.column - 5]['complete']:
                cell.font = Font(name='Arial', size=10, color='9B7735')
    sheet['A1'].font = Font(name='Arial', size=13, bold=True, color='FFFFFF')
    sheet['A1'].fill = PatternFill('solid', fgColor='44504B')
    sheet['A2'].alignment = Alignment(horizontal='right')
    sheet.row_dimensions[1].height = 28
    sheet.row_dimensions[4].height = 40
    sheet.row_dimensions[5].height = 25
    for number in range(6, 11):
        sheet.row_dimensions[number].height = 25
    for column in 'BCDEFGHIJKL':
        sheet.column_dimensions[column].width = 18 if column in 'EF' else 15
    sheet.column_dimensions['A'].width = 26
    sheet.freeze_panes = 'B6'
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_area = 'A1:L20'
    for column in 'ABCDEFG':
        ledger.column_dimensions[column].width = 27 if column not in 'AB' else 18
    ledger.freeze_panes = 'C2'
    ledger.auto_filter.ref = ledger.dimensions
    for row in ledger.iter_rows(min_row=2, min_col=3):
        for cell in row:
            cell.number_format = '#,##0.00;[Red](#,##0.00);0.00'
    output = io.BytesIO()
    book.save(output)
    book.close()
    output.seek(0)
    return output
