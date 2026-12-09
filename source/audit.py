from psycopg.types.json import Jsonb
from source.db import get_db

def log_event(actor_user_id, event_type, target, result, details=None):
    get_db().execute(
        "INSERT INTO audit_log (actor_user_id, event_type, target, result, details) VALUES (%s, %s, %s, %s, %s)",
        (actor_user_id, event_type, target, result,
        Jsonb(details) if details else None),
    )