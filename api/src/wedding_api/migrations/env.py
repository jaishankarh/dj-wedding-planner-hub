"""Alembic environment. Run through `wedding-ops migrate`, which passes the engine
and APP_ENV in `config.attributes`; plain `alembic` CLI use is not supported."""

from alembic import context

config = context.config
engine = config.attributes["engine"]

with engine.connect() as connection:
    context.configure(connection=connection, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations(app_env=config.attributes["app_env"])
