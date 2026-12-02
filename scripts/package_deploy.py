"""Create a deployment ZIP from an explicit allowlist, excluding live data."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_assets import MANIFEST, validate_assets
FILES = [
    'tailwind.config.cjs', 'scripts/build_tailwind.ps1', 'static/tailwind.input.css',
    'document_periods.py', 'tests/test_document_periods.py',
    'app.py', 'manage.py', 'database_items.py', 'company_directory.py', 'document_directory.py', 'document_picklists.py', 'presentation_documents.py', 'document_branding.py', 'specimens.py', 'pdf_editor.py', 'invoice_items.py', 'po_direct_selling.py', 'po_balances.py', 'billing_documents.py', 'billing_document_templates.py', 'invoice_one.py', 'dev.py', 'passenger_wsgi.py', 'requirements.txt', 'requirements-dev.txt',
    'Dockerfile', '.dockerignore', '.gitignore', '.env.example', 'compose.yaml',
    'Caddyfile', 'render.yaml', 'README.md', 'DEPLOY.md', 'CPANEL.md',
    'templates/index.html', 'templates/auth.html', 'templates/error.html', 'templates/database_items.html', 'templates/brand.html', 'templates/specimens.html', 'templates/pdf_editor.html', 'templates/invoice_items.html', 'templates/company_directory.html', 'templates/po_direct_selling.html', 'templates/billing_documents.html', 'templates/wika_document_hub.html',
    'static/styles.css', 'static/responsive.css', 'static/app.js', 'static/specimens.js', 'static/pdf-editor.js', 'static/pdf-editor.css', 'static/invoice-items.js', 'static/company-directory.js', 'static/company-directory.css', 'static/billing-documents.js', 'static/billing-documents.css', 'static/dev-reload.js', 'static/sig-logo.svg', 'static/sig-logo-source.jpg',
    'tests/test_app.py', 'tests/test_company_directory.py', 'tests/test_document_directory.py', 'tests/test_document_contacts.py', 'tests/browser_document_contacts.py', 'tests/browser_document_directory.py', 'tests/browser_letterhead.py', 'tests/browser_company_directory.py', 'tests/test_specimens.py', 'tests/test_saved_logos.py', 'tests/test_invoices.py', 'tests/test_po_direct_selling.py', 'tests/test_po_balances.py', 'tests/test_po_pricing.py', 'tests/test_security.py', 'tests/test_management.py',
    'tests/test_waitress.py', 'tests/test_cpanel.py', 'tests/test_database_items.py', 'tests/test_billing_documents.py', 'tests/browser_billing_documents.py', 'tests/browser_smoke.py', 'tests/browser_specimens.py', 'tests/browser_saved_logos.py', 'tests/browser_invoices.py', 'tests/browser_po_direct_selling.py', 'tests/browser_po_balances.py', 'tests/browser_po_pricing.py',
    'scripts/package_deploy.py', 'scripts/validate_deploy.py', 'scripts/check_cpanel.py', 'scripts/cpanel.sh', 'scripts/cpanel_install.py', 'scripts/create_excel_templates.py', 'scripts/security_scan.py',
    'excel-templates/Template_FBL5N_OPEN_ITEM.xlsx', 'excel-templates/Template_FBL5N_ALL_ITEM.xlsx',
]

CPANEL_FILES = [
    'document_periods.py',
    'app.py', 'manage.py', 'database_items.py', 'company_directory.py', 'document_directory.py', 'document_picklists.py', 'presentation_documents.py', 'document_branding.py', 'specimens.py', 'pdf_editor.py', 'invoice_items.py', 'po_direct_selling.py', 'po_balances.py', 'billing_documents.py', 'billing_document_templates.py', 'invoice_one.py', 'passenger_wsgi.py', 'requirements.txt', 'CPANEL.md',
    'templates/index.html', 'templates/auth.html', 'templates/error.html', 'templates/database_items.html', 'templates/brand.html', 'templates/specimens.html', 'templates/pdf_editor.html', 'templates/invoice_items.html', 'templates/company_directory.html', 'templates/po_direct_selling.html', 'templates/billing_documents.html', 'templates/wika_document_hub.html',
    'static/styles.css', 'static/responsive.css', 'static/app.js', 'static/specimens.js', 'static/pdf-editor.js', 'static/pdf-editor.css', 'static/invoice-items.js', 'static/company-directory.js', 'static/company-directory.css', 'static/billing-documents.js', 'static/billing-documents.css', 'static/sig-logo.svg', 'static/sig-logo-source.jpg',
    'scripts/check_cpanel.py', 'scripts/cpanel.sh', 'scripts/cpanel_install.py', 'scripts/migrate_sqlite_to_mariadb.py', 'scripts/migrate_sqlite_to_postgres.py', 'scripts/security_scan.py',
    'excel-templates/Template_FBL5N_OPEN_ITEM.xlsx', 'excel-templates/Template_FBL5N_ALL_ITEM.xlsx',
]

# Include the DS reports used by the Top Ten dashboards and their shared helpers.
DS_FILES = [
    'aging_all_group.py', 'ds_dashboard.py', 'ds_receipts.py', 'top_ten_ds.py',
    'database_manual_receipts_ds.py', 'templates/database_manual_receipts_ds.html',
    'static/database-manual-receipts-ds.css', 'static/database-manual-receipts-ds.js',
    'ds_trend_report.py', 'ds_trend_workbook.py', 'templates/ds_trend_report.html',
    'static/ds-trend-report.css',
    'templates/aging_all_group.html', 'templates/ds_receipts.html', 'templates/top_ten_ds.html',
    'static/aging-all-group.css', 'static/aging-all-group.js',
    'static/ds-receipts.css', 'static/ds-receipts.js',
    'static/top-ten-ds.css', 'static/top-ten-ds.js',
    'static/data-selection.css', 'static/data-selection.js',
]
FILES.extend(DS_FILES + ['CODE_REVIEW.md', 'tests/test_access_policy.py',
                        'tests/test_sap_date_delete.py', 'tests/browser_sap_date_delete.py',
                        'tests/browser_ar_direct_selling.py',
                        'tests/test_customer_chart.py', 'tests/browser_customer_chart.py',
                        'tests/test_data_quality.py', 'tests/browser_data_notices.py',
                        'tests/test_ds_dashboard.py', 'tests/browser_direct_selling.py',
                        'tests/test_top_ten_ds.py', 'tests/browser_top_ten_ds.py',
                        'tests/test_ds_trend_report.py', 'tests/browser_ds_trend_report.py'])
CPANEL_FILES.extend(DS_FILES + ['CODE_REVIEW.md'])

# Bundle the complete local PDF renderer, including fonts, CMaps and its license.
PDFJS_FILES = sorted(str(path.relative_to(ROOT)).replace('\\', '/')
                     for path in (ROOT / 'static/vendor/pdfjs').rglob('*') if path.is_file())
FILES.extend(PDFJS_FILES)
CPANEL_FILES.extend(PDFJS_FILES)

# Keep deployment archives complete as new app modules, templates, and local
# assets are added. These folders contain runtime code/assets only; live data,
# tests, virtual environments, and backups are outside this allowlist.
RUNTIME_FILES = sorted(
    [path.name for path in ROOT.glob('*.py') if path.name != 'dev.py']
    + [str(path.relative_to(ROOT)).replace('\\', '/')
       for folder in ('templates', 'static')
       for path in (ROOT / folder).rglob('*') if path.is_file()]
)
for archive_files in (FILES, CPANEL_FILES):
    archive_files[:] = list(dict.fromkeys(archive_files + RUNTIME_FILES + [
        'scripts/sqlite_migration.py', 'scripts/migrate_sqlite_to_mariadb.py',
        'scripts/migrate_sqlite_to_postgres.py', 'scripts/verify_sqlite_to_mariadb.py',
        'requirements-cpanel.txt', '.env.cpanel.example', 'scripts/check_assets.py']))
FILES.extend(['tests/test_database_migration.py', 'tests/test_server_databases.py',
              'tests/test_deploy_assets.py', 'tests/browser_login.py', 'tests/browser_logout.py',
              'tests/browser_tooltips.py'])


def verify_archive(archive, names, assets):
    with ZipFile(archive) as output:
        if output.testzip() is not None:
            raise RuntimeError(f'{archive.name}: ZIP rusak')
        if sorted(output.namelist()) != sorted([*names, MANIFEST]):
            raise RuntimeError(f'{archive.name}: daftar file ZIP tidak lengkap')
        if json.loads(output.read(MANIFEST)) != assets:
            raise RuntimeError(f'{archive.name}: manifest aset tidak cocok')
        for name, metadata in assets.items():
            content = output.read(name)
            if len(content) != metadata['size'] or hashlib.sha256(content).hexdigest() != metadata['sha256']:
                raise RuntimeError(f'{archive.name}: isi aset tidak cocok: {name}')


def build_archive(root, archive, names, assets):
    missing = [name for name in names if not (root / name).is_file()]
    missing += [name for name in assets if name not in names]
    if missing:
        raise FileNotFoundError('Paket tidak lengkap: ' + ', '.join(sorted(set(missing))))
    with ZipFile(archive, 'w', ZIP_DEFLATED) as output:
        for name in names:
            output.write(root / name, arcname=name)
        output.writestr(MANIFEST, json.dumps(assets, indent=2, ensure_ascii=False) + '\n')
    verify_archive(archive, names, assets)


def main():
    assets = validate_assets(ROOT)
    print(f'Pemeriksaan aset OK: {len(assets)} file static, gambar dan referensi valid.')
    destination = ROOT / 'deploy-package'
    destination.mkdir(exist_ok=True)
    packages = [('buku-akuntansi-deploy.zip', FILES), ('buku-akuntansi-cpanel.zip', CPANEL_FILES)]
    # Publish only after BOTH archives pass. A failed check keeps previous ZIPs intact.
    with tempfile.TemporaryDirectory(prefix='.package-', dir=destination) as temporary:
        staging = Path(temporary)
        checksums = ''
        for filename, names in packages:
            archive = staging / filename
            build_archive(ROOT, archive, names, assets)
            checksums += hashlib.sha256(archive.read_bytes()).hexdigest() + '  ' + filename + '\n'
        for filename, names in packages:
            archive = destination / filename
            (staging / filename).replace(archive)
            print(f'Package verified: {archive} ({len(names) + 1} files, {archive.stat().st_size} bytes)')
        (staging / 'SHA256SUMS.txt').write_text(checksums, encoding='utf-8')
        (staging / 'SHA256SUMS.txt').replace(destination / 'SHA256SUMS.txt')


if __name__ == '__main__':
    main()
