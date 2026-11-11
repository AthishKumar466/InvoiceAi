"""Regenerates the whole synthetic dataset, in order."""
from . import (
    generate_client_workbook,
    generate_invoices,
    generate_purchase_orders,
    generate_readme,
    generate_scanned_pdfs,
    generate_vendors,
)


def main() -> None:
    generate_vendors.main()
    generate_purchase_orders.main()
    generate_invoices.main()
    generate_scanned_pdfs.main()
    generate_client_workbook.main()
    generate_readme.main()


if __name__ == "__main__":
    main()
