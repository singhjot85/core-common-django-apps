"""
Schema context switching and database helper utilities.
"""

from contextlib import ContextDecorator

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, connection, connections, transaction


def get_public_schema_name() -> str:
    """
    Return the public schema name from settings or default to ``public``.

    Returns:
        str: Configured ``PUBLIC_SCHEMA_NAME``, falling back to ``"public"``.
    """
    return getattr(settings, "PUBLIC_SCHEMA_NAME", "public")


def get_schema_and_alias(using: str | None = None) -> tuple[str, str]:
    """
    Resolve the active ``(db_alias, schema_name)`` pair for a database connection.

    Args:
        using (str, optional): Explicit Django database alias. Defaults to the
            active transaction connection alias.

    Returns:
        tuple[str, str]: ``(db_alias, schema_name)`` for the resolved connection.
    """
    db_alias = using or transaction.get_connection().alias
    conn = connections[db_alias]
    schema_name = str(conn.schema_name)
    return db_alias, schema_name


class core_schema_context(ContextDecorator):
    """
    Context manager and decorator that temporarily switches the active tenant schema.

    Restores the previous tenant (or public schema) when exiting the block.
    """

    def __init__(self, *args, **kwargs) -> None:
        """
        Capture target schema name and database alias.
        """
        self.schema_name = args[0] or get_public_schema_name()
        self.database = kwargs.get(
            "database",
            getattr(settings, "TENANT_DB_ALIAS", DEFAULT_DB_ALIAS),
        )
        super().__init__()

    def __enter__(self) -> None:
        """
        Switch the target database connection to ``self.schema_name``.
        """
        self.connection = connections[self.database]
        self.previous_tenant = connection.tenant
        self.connection.set_schema(self.schema_name)

    def __exit__(self, *exc) -> None:
        """
        Restore the previous tenant or return to the public schema.
        """
        if self.previous_tenant is None:
            self.connection.set_schema_to_public()
        else:
            self.connection.set_tenant(self.previous_tenant)
