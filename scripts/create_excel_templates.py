"""Generate standalone copies of the application's starter Excel templates."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database_items import TEMPLATE_COLUMNS, create_excel_template


def main():
    destination = ROOT / 'excel-templates'
    destination.mkdir(exist_ok=True)
    for dataset, columns in TEMPLATE_COLUMNS.items():
        target = destination / ('Template_' + dataset.upper() + '.xlsx')
        target.write_bytes(create_excel_template(dataset, columns).getvalue())
        print(f'Created: {target}')


if __name__ == '__main__':
    main()
