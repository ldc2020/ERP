from unittest import TestCase

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.models.system import UserModel


class PostgreSQLSchemaTest(TestCase):
    def test_user_table_and_self_reference_quote_reserved_name(self) -> None:
        ddl = str(CreateTable(UserModel.__table__).compile(dialect=postgresql.dialect()))
        self.assertIn('CREATE TABLE "system_user"', ddl)
        self.assertIn('REFERENCES "system_user" (id)', ddl)
