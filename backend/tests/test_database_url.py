from app.db.connection import build_database_url


def test_postgres_url_uses_psycopg_3_and_keeps_neon_connection_parameters():
    database_url = build_database_url(
        "postgresql://user:password@ep.example/neondb?sslmode=require&channel_binding=require"
    )
    assert database_url.drivername == "postgresql+psycopg"
    assert database_url.query["sslmode"] == "require"
    assert database_url.query["channel_binding"] == "require"
