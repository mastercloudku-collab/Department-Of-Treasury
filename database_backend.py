"""Small DB-API compatibility layer for SQLite development and SQL hosting.

Set BUKU_DATABASE to a MariaDB or PostgreSQL URL in production. Local file paths
keep using SQLite.
"""
from __future__ import annotations

import re
import os
import shutil
import sqlite3
import subprocess
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlsplit


class Row:
    """A row that supports both SQLite's integer and named indexing."""
    def __init__(self, values, names):
        self._values = tuple(values)
        self._names = tuple(names)
        self._mapping = dict(zip(self._names, self._values))

    def __getitem__(self, key):
        return self._values[key] if isinstance(key, int) else self._mapping[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return self._names


class Cursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = cursor.lastrowid
        self.rowcount = cursor.rowcount
        self.description = cursor.description

    def _row(self, value):
        if value is None:
            return None
        if isinstance(value, dict):
            return Row(value.values(), value.keys())
        return Row(value, [column[0] for column in self.description])

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        for row in self._cursor:
            yield self._row(row)


def is_mariadb(database):
    return isinstance(database, str) and database.startswith(("mysql://", "mariadb://"))


def is_postgres(database):
    return isinstance(database, str) and database.startswith(("postgresql://", "postgres://"))


def is_server_database(database):
    return is_mariadb(database) or is_postgres(database)


def _mysql_sql(sql):
    sql = sql.strip()
    if sql.upper().startswith("PRAGMA "):
        return sql
    sql = re.sub(r"^BEGIN IMMEDIATE$", "START TRANSACTION", sql, flags=re.I)
    sql = re.sub(r"\bCAST\(([^()]+)\s+AS\s+TEXT\)", r"CAST(\1 AS CHAR)", sql, flags=re.I)
    sql = re.sub(r"\bCAST\(([^()]+)\s+AS\s+INTEGER\)", r"CAST(\1 AS SIGNED)", sql, flags=re.I)
    if re.match(r"^(CREATE|ALTER)\s+TABLE\b", sql, re.I):
        sql = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGINT AUTO_INCREMENT PRIMARY KEY", sql, flags=re.I)
        sql = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\b(?!\s+CHECK)", "BIGINT AUTO_INCREMENT PRIMARY KEY", sql, flags=re.I)
        sql = re.sub(r"\bTEXT\s+(PRIMARY\s+KEY|NOT\s+NULL\s+UNIQUE|UNIQUE)\b", r"VARCHAR(255) \1", sql, flags=re.I)
        sql = re.sub(r"\bTEXT\b", "MEDIUMTEXT", sql, flags=re.I)
        sql = re.sub(r"\bBLOB\b", "MEDIUMBLOB", sql, flags=re.I)
        sql = re.sub(r"\bINTEGER\b", "BIGINT", sql, flags=re.I)
    sql = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT IGNORE INTO", sql, flags=re.I)
    sql = re.sub(r"\bjson_each\(([^()]*)\)", r"JSON_TABLE(\1, '$[*]' COLUMNS(value VARCHAR(2048) PATH '$')) AS json_rows", sql, flags=re.I)
    sql = re.sub(r"\bjson_type\(", "JSON_TYPE(", sql, flags=re.I)
    sql = re.sub(r"\bjson_extract\(", "JSON_EXTRACT(", sql, flags=re.I)
    sql = re.sub(r"\bCOLLATE\s+NOCASE\b", "", sql, flags=re.I)
    sql = re.sub(r"CAST\(JSON_EXTRACT\(([^,]+),\s*([^)]*)\)\s+AS\s+CHAR\)",
                 r"JSON_UNQUOTE(JSON_EXTRACT(\1, \2))", sql, flags=re.I)
    sql = re.sub(r"\?", "%s", sql)
    upsert = re.search(r"\s+ON\s+CONFLICT\s*\([^)]*\)\s+DO\s+UPDATE\s+SET\s+", sql, re.I)
    if upsert:
        sql = sql[:upsert.start()] + " ON DUPLICATE KEY UPDATE " + sql[upsert.end():]
        sql = re.sub(r"excluded\.([A-Za-z_][A-Za-z0-9_]*)", r"VALUES(\1)", sql, flags=re.I)
    return sql


class MariaConnection:
    def __init__(self, database, timeout=10):
        import pymysql
        from pymysql.cursors import DictCursor

        parsed = urlsplit(database)
        if parsed.scheme not in ("mysql", "mariadb") or not parsed.hostname or not parsed.path.strip("/"):
            raise ValueError("BUKU_DATABASE harus berupa mysql://user:password@host:3306/database")
        self._error = pymysql
        self.is_mariadb = True
        self._explicit_transaction = False
        options = parse_qs(parsed.query)
        unix_socket = options.get('unix_socket', [None])[0]
        self.raw = pymysql.connect(host=parsed.hostname, port=parsed.port or 3306,
                                   user=unquote(parsed.username or ""), password=unquote(parsed.password or ""),
                                   database=unquote(parsed.path.strip("/")), charset="utf8mb4",
                                   unix_socket=unix_socket,
                                   cursorclass=DictCursor, autocommit=False,
                                   connect_timeout=timeout, read_timeout=60, write_timeout=60)

    def execute(self, sql, parameters=()):
        stripped = sql.strip()
        upper = stripped.upper()
        if upper.startswith("PRAGMA TABLE_INFO("):
            table = stripped[stripped.index("(") + 1:stripped.rindex(")")].strip(" `\"'")
            cursor = self.raw.cursor()
            cursor.execute("SHOW COLUMNS FROM `" + table.replace("`", "``") + "`")
            rows = cursor.fetchall()
            return Cursor(_RowsCursor([(i, row["Field"]) for i, row in enumerate(rows)], ("cid", "name")))
        if upper.startswith("PRAGMA DATABASE_LIST"):
            cursor = self.raw.cursor()
            cursor.execute("SELECT DATABASE() AS name")
            name = cursor.fetchone()["name"]
            return Cursor(_RowsCursor([(0, "main", name)], ("seq", "name", "file")))
        if "SQLITE_MASTER" in upper:
            match = re.search(r"name\s*=\s*'([^']+)'", stripped, re.I)
            table = match.group(1) if match else ""
            cursor = self.raw.cursor()
            cursor.execute("SHOW CREATE TABLE `" + table.replace("`", "``") + "`")
            created = cursor.fetchone()
            definition = next((value for value in created.values()
                               if isinstance(value, str) and value.upper().startswith("CREATE TABLE")), "") if created else ""
            return Cursor(_RowsCursor([(definition,)], ("sql",)))
        if upper.startswith("PRAGMA "):
            return Cursor(_RowsCursor([], ()))
        sql = _mysql_sql(sql)
        if sql.upper().startswith("START TRANSACTION"):
            self._explicit_transaction = True
        if re.match(r"CREATE\s+TABLE\b", sql, re.I):
            sql = sql.rstrip().rstrip(";") + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        cursor = self.raw.cursor()
        try:
            cursor.execute(sql, tuple(parameters or ()))
        except self._error.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        except self._error.OperationalError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        except self._error.MySQLError as exc:
            raise sqlite3.Error(str(exc)) from exc
        return Cursor(cursor)

    def executemany(self, sql, parameters):
        cursor = self.raw.cursor()
        try:
            cursor.executemany(_mysql_sql(sql), list(parameters))
        except self._error.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        except self._error.OperationalError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        except self._error.MySQLError as exc:
            raise sqlite3.Error(str(exc)) from exc
        return Cursor(cursor)

    def executescript(self, sql):
        result = None
        for statement in sql.split(";"):
            if statement.strip():
                result = self.execute(statement)
        return result

    def commit(self):
        self.raw.commit()
        self._explicit_transaction = False

    def rollback(self):
        self.raw.rollback()
        self._explicit_transaction = False

    @property
    def in_transaction(self):
        return self._explicit_transaction

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.rollback()
        else:
            self.commit()


class _RowsCursor:
    def __init__(self, rows, names):
        self.rows, self.names = rows, names
        self.description = [(name,) for name in names]
        self.lastrowid = None
        self.rowcount = len(rows)

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def __iter__(self):
        return iter(self.fetchall())


def _postgres_sql(sql):
    sql = sql.strip().rstrip(";")
    ignore_conflict = bool(re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", sql, re.I))
    sql = re.sub(r"^BEGIN\s+IMMEDIATE$", "BEGIN", sql, flags=re.I)
    sql = re.sub(r"\bCOLLATE\s+NOCASE\s+LIKE\s+\?", "ILIKE %s", sql, flags=re.I)
    sql = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", sql, flags=re.I)
    if re.match(r"^CREATE\s+TABLE\b", sql, re.I):
        sql = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", sql, flags=re.I)
        sql = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\b(?!\s+CHECK)", "BIGSERIAL PRIMARY KEY", sql, flags=re.I)
        sql = re.sub(r"\bDATETIME\b", "TIMESTAMP", sql, flags=re.I)
        sql = re.sub(r"\bMEDIUMTEXT\b", "TEXT", sql, flags=re.I)
        sql = re.sub(r"\b(?:LONG|MEDIUM)?BLOB\b", "BYTEA", sql, flags=re.I)
        sql = re.sub(r"\bINTEGER\b", "BIGINT", sql, flags=re.I)
        sql = re.sub(r"\bTEXT\s+(NOT\s+NULL\s+)?DEFAULT\s+CURRENT_TIMESTAMP\b",
                     lambda match: "TEXT " + (match.group(1) or "") + "DEFAULT (CURRENT_TIMESTAMP::text)", sql, flags=re.I)
    if re.match(r"^ALTER\s+TABLE\b", sql, re.I):
        sql = re.sub(r"\bDATETIME\b", "TIMESTAMP", sql, flags=re.I)
        sql = re.sub(r"\bMEDIUMTEXT\b", "TEXT", sql, flags=re.I)
        sql = re.sub(r"\b(?:LONG|MEDIUM)?BLOB\b", "BYTEA", sql, flags=re.I)
        sql = re.sub(r"\bINTEGER\b", "BIGINT", sql, flags=re.I)
    sql = re.sub(r"\bjson_each\(([^()]*)\)", r"jsonb_array_elements_text((\1)::jsonb) AS json_rows(value)", sql, flags=re.I)
    sql = re.sub(r"\binstr\(", "strpos(", sql, flags=re.I)
    sql = re.sub(r"\?", "%s", sql)
    if re.match(r"^INSERT\s+INTO\b", sql, re.I) and "ON CONFLICT" not in sql.upper() and ignore_conflict:
        sql += " ON CONFLICT DO NOTHING"
    return sql


class PostgresCursor:
    def __init__(self, cursor, lastrowid=None):
        self._cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount
        self.description = cursor.description

    def _row(self, value):
        if value is None:
            return None
        if isinstance(value, dict):
            return Row(value.values(), value.keys())
        return Row(value, [column.name if hasattr(column, 'name') else column[0]
                           for column in self.description])

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        for row in self._cursor:
            yield self._row(row)


class PostgresConnection:
    """Translate the application's SQLite-flavoured SQL for PostgreSQL."""
    is_postgres = True

    def __init__(self, database, timeout=10):
        import psycopg
        from psycopg.rows import tuple_row

        parsed = urlsplit(database)
        if parsed.scheme not in ("postgres", "postgresql") or not parsed.hostname or not parsed.path.strip("/"):
            raise ValueError("BUKU_DATABASE harus berupa postgresql://user:password@host:5432/database")
        self._error = psycopg
        self.raw = psycopg.connect(database, connect_timeout=timeout, row_factory=tuple_row)
        self.database_name = unquote(parsed.path.strip("/"))

    def _compatibility_query(self, sql):
        stripped, upper = sql.strip(), sql.strip().upper()
        table_info = re.match(r"PRAGMA\s+TABLE_INFO\(([^)]+)\)", stripped, re.I)
        if table_info:
            table = table_info.group(1).strip(" `\"'")
            return ("SELECT ordinal_position - 1 AS cid, column_name AS name FROM information_schema.columns "
                    "WHERE table_schema=current_schema() AND table_name=%s ORDER BY ordinal_position", (table,))
        if upper.startswith("PRAGMA DATABASE_LIST"):
            return ("SELECT 0 AS seq, 'main' AS name, current_database() AS file", ())
        if upper.startswith("PRAGMA INTEGRITY_CHECK"):
            return ("SELECT 'ok' AS integrity_check", ())
        if upper.startswith("PRAGMA WAL_CHECKPOINT"):
            return ("SELECT 0 AS busy", ())
        if upper.startswith("PRAGMA "):
            return ("SELECT 1", ())
        if "SQLITE_MASTER" in upper:
            match = re.search(r"name\s*=\s*'([^']+)'", stripped, re.I)
            table = match.group(1) if match else ""
            return ("SELECT COALESCE(string_agg(pg_get_constraintdef(c.oid), ' '), '') AS sql "
                    "FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid "
                    "JOIN pg_namespace n ON n.oid=t.relnamespace "
                    "WHERE n.nspname=current_schema() AND t.relname=%s AND c.contype='c'", (table,))
        return None

    def _last_insert_id(self, sql, params):
        match = re.match(r"INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?", sql, re.I)
        if not match:
            return None
        columns = match.group(2) or ""
        if re.search(r"\bid\b", columns, re.I):
            return None
        cursor = self.raw.cursor()
        # Lookup the column first: several application tables use natural or
        # composite keys and have no id column at all.
        cursor.execute("SELECT pg_get_serial_sequence(table_name, column_name) "
                       "FROM information_schema.columns WHERE table_schema=current_schema() "
                       "AND table_name=%s AND column_name='id'", (match.group(1),))
        row = cursor.fetchone()
        sequence = row[0] if row else None
        if not sequence:
            return None
        cursor.execute("SELECT currval(%s::regclass)", (sequence,))
        row = cursor.fetchone()
        return row[0] if row and row[0] is not None else None

    def execute(self, sql, parameters=()):
        compatibility = self._compatibility_query(sql)
        cursor = self.raw.cursor()
        try:
            if compatibility:
                statement, params = compatibility
                cursor.execute(statement, params)
                return PostgresCursor(cursor)
            immediate = sql.strip().upper() == 'BEGIN IMMEDIATE'
            statement = _postgres_sql(sql)
            cursor.execute(statement, tuple(parameters or ()))
            if immediate:
                # SQLite's BEGIN IMMEDIATE reserves the writer slot up front.
                # A transaction-level advisory lock gives PostgreSQL equivalent
                # serialization for the application's read-then-write handlers.
                cursor.execute('SELECT pg_advisory_xact_lock(1128352846, 0)')
            lastrowid = (self._last_insert_id(statement, parameters)
                         if statement.upper().startswith("INSERT INTO") and cursor.rowcount > 0 else None)
            return PostgresCursor(cursor, lastrowid)
        except self._error.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        except self._error.OperationalError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        except self._error.Error as exc:
            raise sqlite3.Error(str(exc)) from exc

    def executemany(self, sql, parameters):
        cursor = self.raw.cursor()
        try:
            cursor.executemany(_postgres_sql(sql), list(parameters))
            return PostgresCursor(cursor)
        except self._error.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        except self._error.OperationalError as exc:
            raise sqlite3.OperationalError(str(exc)) from exc
        except self._error.Error as exc:
            raise sqlite3.Error(str(exc)) from exc

    def executescript(self, sql):
        result = None
        for statement in sql.split(";"):
            if statement.strip():
                result = self.execute(statement)
        return result

    @property
    def in_transaction(self):
        return self.raw.info.transaction_status != self._error.pq.TransactionStatus.IDLE

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.rollback()
        else:
            self.commit()


def connect(database, timeout=10):
    if is_postgres(database):
        return PostgresConnection(database, timeout=timeout)
    if is_mariadb(database):
        return MariaConnection(database, timeout=timeout)
    return sqlite3.connect(database, timeout=timeout)


def row_factory():
    return sqlite3.Row


def dump_mariadb(connection, destination):
    """Write a portable SQL backup without relying on a hosting mysqldump binary."""
    raw = connection.raw
    with open(destination, "x", encoding="utf-8", newline="\n") as output:
        output.write("SET NAMES utf8mb4;\nSET FOREIGN_KEY_CHECKS=0;\n")
        cursor = raw.cursor()
        cursor.execute("SHOW TABLES")
        tables = [next(iter(row.values())) for row in cursor.fetchall()]
        for table in tables:
            identifier = "`" + str(table).replace("`", "``") + "`"
            cursor.execute("SHOW CREATE TABLE " + identifier)
            created = cursor.fetchone()
            create_sql = next(value for value in created.values()
                              if isinstance(value, str) and value.upper().startswith("CREATE TABLE"))
            output.write("\nDROP TABLE IF EXISTS " + identifier + ";\n" + create_sql + ";\n")
            output.write("START TRANSACTION;\n")
            cursor.execute("SHOW COLUMNS FROM " + identifier)
            columns = [column['Field'] for column in cursor.fetchall()
                       if 'GENERATED' not in column.get('Extra', '').upper()]
            column_sql = ",".join("`" + name.replace("`", "``") + "`" for name in columns)
            cursor.execute("SELECT " + column_sql + " FROM " + identifier)
            while True:
                rows = cursor.fetchmany(250)
                if not rows:
                    break
                for row in rows:
                    values = []
                    for value in row.values():
                        if value is None:
                            values.append("NULL")
                        elif isinstance(value, (bytes, bytearray, memoryview)):
                            values.append("X'" + bytes(value).hex() + "'")
                        elif isinstance(value, (int, float, Decimal)):
                            values.append(str(value))
                        elif isinstance(value, (date, datetime)):
                            encoded = value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
                            values.append("CONVERT(0x" + encoded.encode("utf-8").hex() + " USING utf8mb4)")
                        else:
                            encoded = str(value).encode("utf-8").hex()
                            values.append("CONVERT(0x" + encoded + " USING utf8mb4)" if encoded else "''")
                    output.write("INSERT INTO " + identifier + " (" + column_sql + ") VALUES (" +
                                 ",".join(values) + ");\n")
            output.write("COMMIT;\n")
        output.write("SET FOREIGN_KEY_CHECKS=1;\n")


def dump_postgres(database, destination):
    """Create a plain SQL backup using PostgreSQL's matching pg_dump client."""
    parsed = urlsplit(database)
    executable = shutil.which('pg_dump')
    if not executable:
        raise RuntimeError('pg_dump tidak tersedia di hosting. Minta penyedia hosting mengaktifkan utilitas PostgreSQL client.')
    environment = os.environ.copy()
    environment.update(PGHOST=parsed.hostname or 'localhost', PGPORT=str(parsed.port or 5432),
                       PGUSER=unquote(parsed.username or ''), PGPASSWORD=unquote(parsed.password or ''),
                       PGDATABASE=unquote(parsed.path.strip('/')))
    query = parse_qs(parsed.query)
    if query.get('sslmode'):
        environment['PGSSLMODE'] = query['sslmode'][0]
    try:
        result = subprocess.run([executable, '--no-password', '--no-owner', '--no-acl',
                                 '--format=plain', '--file', str(destination)], env=environment,
                                capture_output=True, text=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('pg_dump gagal dijalankan: ' + str(exc)) from exc
    if result.returncode:
        raise RuntimeError((result.stderr or 'pg_dump mengembalikan status gagal.').strip())

