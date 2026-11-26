from sqlalchemy.engine import URL, make_url


def build_database_url(value: str) -> URL:
    """Use Psycopg 3 explicitly while retaining query parameters such as Neon TLS settings."""
    database_url = make_url(value)
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+psycopg")
    return database_url
