"""
Central settings for the Flask app (replaces .env).

Safe to push to GitHub:  it only holds NON-secret defaults (RDS endpoint,
username, db name, port). The PASSWORD and SECRET_KEY are read from environment
variables / a Kubernetes Secret at run time and are NEVER hard-coded here.

Pick a config with the APP_CONFIG env var:
    APP_CONFIG=development   -> local (uses DB_HOST env, else SQLite fallback)
    APP_CONFIG=production    -> AWS RDS (endpoint below; password via env)
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))


def build_uri(host, user, password, port, name):
    if host:
        return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}"
    # no DB_HOST -> local SQLite so the app still runs with zero setup
    return "sqlite:///" + os.path.join(BASE, "local.db")


class Config:
    """Base / development defaults. Environment variables always win."""
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    DB_HOST = os.getenv("DB_HOST", "")            # e.g. "db" under docker-compose
    DB_USER = os.getenv("DB_USER", "lms")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")    # <-- keep OUT of git
    DB_NAME = os.getenv("DB_NAME", "campus_lms")
    DB_PORT = os.getenv("DB_PORT", "3306")

    SQLALCHEMY_DATABASE_URI = build_uri(DB_HOST, DB_USER, DB_PASSWORD, DB_PORT, DB_NAME)

    # ---- S3 (serverless file storage). Empty = feature hidden. ----
    S3_BUCKET = os.getenv("S3_BUCKET", "")            # e.g. dilwl-lms-files-benny
    AWS_REGION = os.getenv("AWS_REGION", "us-east-1")


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    """AWS RDS. Endpoint/user/db are fine to commit; PASSWORD comes from env."""
    DEBUG = False

    # ---- your AWS RDS instance (non-secret, ok to push) ----
    DB_HOST = os.getenv("DB_HOST", "database-1.cotjzekvt78t.us-east-1.rds.amazonaws.com")
    DB_USER = os.getenv("DB_USER", "Admin4122")
    DB_NAME = os.getenv("DB_NAME", "campus_lms")
    DB_PORT = os.getenv("DB_PORT", "3306")
    # ---- secret: MUST be supplied at run time, e.g. ----
    #   export DB_PASSWORD='********'          (local test)
    #   kubectl create secret generic lms-db-secret --from-literal=DB_PASSWORD=...
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")

    SQLALCHEMY_DATABASE_URI = build_uri(DB_HOST, DB_USER, DB_PASSWORD, DB_PORT, DB_NAME)


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}
