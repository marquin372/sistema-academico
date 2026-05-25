import os
import sqlite3
from contextlib import contextmanager
from typing import Any, cast

# ==========================================
# MYSQL
# ==========================================

class MySQLDependencyError(RuntimeError):
    pass


try:
    import mysql.connector as mysql
    from mysql.connector import Error as MySQLError
    from mysql.connector import IntegrityError as MySQLIntegrityError

except ImportError:
    mysql = None
    MySQLError = MySQLDependencyError
    MySQLIntegrityError = None


# ==========================================
# CONFIG
# ==========================================

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "database": os.getenv(
        "MYSQL_DATABASE",
        "sistema_academico"
    ),
    "connection_timeout": 2
}

SQLITE_PATH = "sistema_academico.sqlite3"

MYSQL_REQUIRED = (
    os.getenv(
        "MYSQL_REQUIRED",
        ""
    ).lower() in
    {"1", "true", "yes"}
)

DatabaseError = (MySQLError, sqlite3.DatabaseError)
IntegrityError = (
    (MySQLIntegrityError, sqlite3.IntegrityError)
    if MySQLIntegrityError
    else (sqlite3.IntegrityError,)
)

_engine = None


# ==========================================
# CONEXÕES
# ==========================================

def _connect_mysql():

    if mysql is None:

        raise MySQLDependencyError(
            "mysql connector nao instalado"
        )

    return mysql.connect(**DB_CONFIG)


def _connect_sqlite():

    connection = sqlite3.connect(
        SQLITE_PATH
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA foreign_keys=ON"
    )

    _ensure_sqlite_schema(
        connection
    )

    return connection


def _ensure_engine():

    global _engine

    if _engine:
        return _engine

    try:

        connection = _connect_mysql()

        connection.close()

        _engine = "mysql"

    except Exception:

        if MYSQL_REQUIRED:
            raise

        _engine = "sqlite"

    return _engine


def is_sqlite():

    return (
        _ensure_engine()
        == "sqlite"
    )


def database_label():

    if is_sqlite():

        return (
            f"SQLite ({SQLITE_PATH})"
        )

    return "MySQL"


# ==========================================
# TABELAS SQLITE
# ==========================================

def _ensure_sqlite_schema(connection):

    connection.executescript(
        """

    CREATE TABLE IF NOT EXISTS alunos(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        nome TEXT NOT NULL,

        cpf TEXT UNIQUE NOT NULL,

        matricula TEXT UNIQUE NOT NULL,

        curso TEXT NOT NULL,

        criado_em TEXT
        DEFAULT CURRENT_TIMESTAMP
    );


    CREATE TABLE IF NOT EXISTS professores(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        nome TEXT NOT NULL,

        cpf TEXT UNIQUE NOT NULL,

        registro TEXT UNIQUE NOT NULL,

        area TEXT NOT NULL,

        criado_em TEXT
        DEFAULT CURRENT_TIMESTAMP
    );


    CREATE TABLE IF NOT EXISTS disciplinas(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        nome TEXT NOT NULL,

        codigo TEXT UNIQUE NOT NULL,

        carga_horaria INTEGER NOT NULL,

        professor_id INTEGER,

        criado_em TEXT
        DEFAULT CURRENT_TIMESTAMP,

        FOREIGN KEY(professor_id)
        REFERENCES professores(id)
        ON DELETE SET NULL
    );


    CREATE TABLE IF NOT EXISTS matriculas(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        aluno_id INTEGER NOT NULL,

        disciplina_id INTEGER NOT NULL,

        ativo INTEGER DEFAULT 1,

        nota1 REAL,

        nota2 REAL,

        faltas INTEGER DEFAULT 0,

        removido_em TEXT,

        criado_em TEXT
        DEFAULT CURRENT_TIMESTAMP,

        UNIQUE(
            aluno_id,
            disciplina_id
        ),

        FOREIGN KEY(aluno_id)
        REFERENCES alunos(id)
        ON DELETE CASCADE,

        FOREIGN KEY(disciplina_id)
        REFERENCES disciplinas(id)
        ON DELETE CASCADE

    );

    CREATE TABLE IF NOT EXISTS usuarios(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        nome TEXT NOT NULL,

        usuario TEXT UNIQUE NOT NULL,

        senha_hash TEXT NOT NULL,

        criado_em TEXT
        DEFAULT CURRENT_TIMESTAMP
    );

    """)

    _ensure_sqlite_columns(connection)

    _seed_sqlite(connection)

    connection.commit()


def _ensure_sqlite_columns(connection):

    colunas_matriculas = {
        coluna["name"]
        for coluna in connection.execute("PRAGMA table_info(matriculas)").fetchall()
    }

    if "nota1" not in colunas_matriculas:
        connection.execute("ALTER TABLE matriculas ADD COLUMN nota1 REAL")

    if "nota2" not in colunas_matriculas:
        connection.execute("ALTER TABLE matriculas ADD COLUMN nota2 REAL")

    if "faltas" not in colunas_matriculas:
        connection.execute("ALTER TABLE matriculas ADD COLUMN faltas INTEGER DEFAULT 0")


# ==========================================
# DADOS DE TESTE
# ==========================================

def _seed_sqlite(connection):

    connection.execute(
        """
        INSERT OR IGNORE INTO professores
        (nome,cpf,registro,area)

        VALUES(?,?,?,?)
        """,

        (
            "Mariana Souza",
            "111.222.333-44",
            "PROF001",
            "Programacao"
        )
    )

    connection.execute(
        """

        INSERT OR IGNORE INTO alunos
        (nome,cpf,matricula,curso)

        VALUES

        (?,?,?,?),

        (?,?,?,?)

        """,

        (

            "Felipe Santos",
            "555.666.777-88",
            "2026001",
            "Sistemas de Informacao",

            "Ana Lima",
            "999.888.777-66",
            "2026002",
            "Ciencia da Computacao"
        )
    )

    connection.execute(
        """

        INSERT OR IGNORE INTO disciplinas
        (nome,codigo,carga_horaria,professor_id)

        SELECT
        ?,
        ?,
        ?,
        id

        FROM professores

        WHERE registro=?

        """,

        (
            "Programacao Orientada a Objetos",
            "POO101",
            80,
            "PROF001"
        )
    )

    connection.execute(
        """

        INSERT OR IGNORE INTO matriculas
        (aluno_id,disciplina_id)

        SELECT
        a.id,
        d.id

        FROM alunos a

        JOIN disciplinas d

        ON d.codigo=?

        WHERE a.matricula
        IN (?,?)

        """,

        (
            "POO101",
            "2026001",
            "2026002"
        )
    )


# ==========================================
# CONTEXT MANAGER
# ==========================================

@contextmanager
def get_connection():

    engine = _ensure_engine()

    connection = (
        _connect_sqlite()
        if engine=="sqlite"
        else _connect_mysql()
    )

    try:

        yield connection

    except Exception:

        connection.rollback()

        raise

    else:

        connection.commit()

    finally:

        connection.close()


# ==========================================
# ADAPTADOR
# ==========================================

def _prepare_query(query):

    if is_sqlite():

        return query.replace(
            "%s",
            "?"
        )

    return query


# ==========================================
# CRUD
# ==========================================

def fetch_all(
    query,
    params=None
):

    with get_connection() as connection:

        cursor = (
            connection.cursor()

            if is_sqlite()

            else connection.cursor(
                dictionary=True
            ) # type: ignore
        )

        cursor.execute(
            _prepare_query(query),
            params or ()
        )

        rows = cursor.fetchall()

        cursor.close()

        if is_sqlite():
            return [
                dict(cast(Any, r))
                for r in rows
            ]

        return rows


def fetch_one(
    query,
    params=None
):

    with get_connection() as connection:

        cursor = (
            connection.cursor()

            if is_sqlite()

            else connection.cursor(
                dictionary=True
            ) # type: ignore
        )

        cursor.execute(
            _prepare_query(query),
            params or ()
        )

        row = cursor.fetchone()

        cursor.close()

        if row is None:
            return None

        return (
            dict(cast(Any, row))
            if is_sqlite()
            else row
        )


def execute(
    query,
    params=None
):

    with get_connection() as connection:

        cursor = connection.cursor()

        cursor.execute(
            _prepare_query(query),
            params or ()
        )

        last_id = cursor.lastrowid

        cursor.close()

        return last_id


# ==========================================
# TESTE
# ==========================================

if __name__ == "__main__":

    print(
        "Banco:",
        database_label()
    )

    alunos = fetch_all(
        "SELECT * FROM alunos ORDER BY nome"
    )

    for aluno in alunos:

        print(aluno)
