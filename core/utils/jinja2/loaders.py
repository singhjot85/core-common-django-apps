"""
Load named template fields from one model in the current tenant schema.
"""

from django.db import connection
from jinja2 import BaseLoader, TemplateNotFound


class ModelTemplateLoader(BaseLoader):
    """
    Resolve schema-qualified template fields through a bound model.
    """

    def __init__(self, model):
        """
        Bind the loader to one concrete template model.
        """
        self.model = model

    def get_source(self, environment, name: str):
        """
        Return source and an update check for a validated template name.

        Names have the form ``schema::interface_type::field.extension``.
        A name from another schema, model field, or extension is unavailable.
        """
        try:
            schema, interface_type, field_file = name.split("::", 2)
            field, extension = field_file.rsplit(".", 1)
        except ValueError as exc:
            raise TemplateNotFound(name) from exc

        if not schema or not interface_type or not field or not extension:
            raise TemplateNotFound(name)
        if "::" in field_file or schema != connection.schema_name:
            raise TemplateNotFound(name)
        if self.model.TEMPLATE_FIELDS.get(field) != extension:
            raise TemplateNotFound(name)

        source = self.model.get_template_source(interface_type, field)
        if source is None:
            raise TemplateNotFound(name)

        return (
            source,
            f"db://{self.model._meta.label_lower}/{name}",
            lambda: (
                connection.schema_name == schema
                and self.model.get_template_source(interface_type, field) == source
            ),
        )
