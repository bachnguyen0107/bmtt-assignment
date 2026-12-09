import os

import psycopg
from psycopg.rows import dict_row
from flask import g
from dotenv import load_dotenv

load_dotenv()


def get_db():
    if "db" not in g:
        g.db = psycopg.connect(
            os.environ["DATABASE_URL"],
            row_factory=dict_row,
            autocommit=True,
        )
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()