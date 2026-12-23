"""Ingram Micro wording and flags for the common generated-tool registrar (see generated.py)."""
# No live Ingram Micro account has run any generated tool yet.
UNTESTED = True
# Searches and quotes sent as POST are reads: the client may repeat them like a GET.
READ_POST_KWARGS = {"read_only": True}

EFFECTS = {
    "ingrammicro_orders_create_v7": "Places a real purchase order against the reseller's net-terms account and cannot be undone by this tool "
    "(a cancel is only possible before it reaches the warehouse). Sent once, never retried.",
    "ingrammicro_orders_create_v6": "Places a real purchase order against the reseller's net-terms account and cannot be undone by this tool "
    "(a cancel is only possible before it reaches the warehouse). Sent once, never retried.",
    "ingrammicro_orders_modify_v6": "Changes an existing order (notes, ship-to, lines) in Ingram Micro; the previous values are not kept "
    "and cannot be restored by this tool.",
    "ingrammicro_orders_cancel_v6": "Cancels the order in Ingram Micro. A cancelled order cannot be restored; place a new order instead.",
    "ingrammicro_quotes_create_v6": "Creates a new quote in Ingram Micro. It is not deleted by this tool; it expires on its own.",
    "ingrammicro_returns_create_v6": "Opens a real return request (RMA) in Ingram Micro. This tool cannot withdraw it.",
}
NOT_IDEMPOTENT = frozenset(
    ("ingrammicro_orders_create_v7", "ingrammicro_orders_create_v6", "ingrammicro_quotes_create_v6", "ingrammicro_returns_create_v6")
)
