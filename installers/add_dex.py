"""Add the compiled Android entry point before aligning and signing the APK."""
import sys
from zipfile import ZIP_DEFLATED, ZipFile

with ZipFile(sys.argv[1], "a", compression=ZIP_DEFLATED) as apk:
    apk.write(sys.argv[2], "classes.dex")
