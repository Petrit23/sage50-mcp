import pytest

from sage50_mcp.sqlguard import QueryRejected, check_select, literal


@pytest.mark.parametrize("sql", [
    "SELECT * FROM STOCK",
    "  select ACCOUNT_REF from SALES_LEDGER where NAME = 'Delete Me Ltd';",
    "SELECT NAME FROM SALES_LEDGER WHERE NAME LIKE '%update%'",
])
def test_accepts_plain_selects(sql):
    assert check_select(sql).lower().lstrip().startswith("select")


@pytest.mark.parametrize("sql", [
    "DELETE FROM SALES_LEDGER",
    "UPDATE STOCK SET QTY_IN_STOCK = 0",
    "SELECT 1; DROP TABLE STOCK",
    "SELECT * INTO X FROM STOCK",
    "SELECT * FROM STOCK -- sneaky",
    "INSERT INTO STOCK VALUES (1)",
    "",
])
def test_rejects_everything_else(sql):
    with pytest.raises(QueryRejected):
        check_select(sql)


def test_literal_escapes_quotes():
    assert literal("O'Connell") == "'O''Connell'"
    assert literal(5) == "5" and literal(None) == "NULL"
