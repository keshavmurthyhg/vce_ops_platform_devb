"""Refresh the Excel product catalog from one Windchill environment.

This is an explicit maintenance command, not part of the DCN runtime flow.
Start and sign in to the selected environment's Edge automation session, then run:

    python -m Windchill_automation.scripts.update_product_workbook DEVA
"""
from argparse import ArgumentParser
import time

from openpyxl import load_workbook

from Windchill_automation.module.dropdown_config import CONFIG_PATH, _load, is_selectable_product
from Windchill_automation.module import wc_driver
from Windchill_automation.module.wc_driver import build_driver, set_environment


def discover_products(driver):
    """Load the complete virtualized Products grid from Windchill."""
    driver.get(f"{wc_driver.TEST_WC_BASE}/app/#ptc1/comp/netmarkets.product.list")
    time.sleep(5)
    # Windchill's grid normally buffers only the visible rows. Request one
    # maintenance-sized page so the complete catalog is present in its store.
    try:
        driver.execute_script(
            """
            const component = Ext.getCmp('netmarkets.product.list');
            const store = component && (component.getStore ? component.getStore() : component.store);
            if (store) store.load({params: {start: 0, limit: 500}});
            """
        )
    except Exception:
        # This Windchill build can throw after dispatching the load request.
        # The store still completes asynchronously, so verify it below.
        pass

    deadline = time.time() + 30
    while time.time() < deadline:
        result = driver.execute_script(
            """
            const component = Ext.getCmp('netmarkets.product.list');
            const store = component && (component.getStore ? component.getStore() : component.store);
            if (!store) return {count: 0, total: 0, products: []};
            const products = store.getRange().map(function (record) {
              const value = record.get('name');
              return typeof value === 'string' ? value : (value.label || value.comparable || '');
            }).filter(Boolean);
            return {count: products.length, total: store.getTotalCount(), products: products};
            """
        )
        if result["products"] and result["count"] >= result["total"]:
            return sorted(
                {value for value in result["products"] if is_selectable_product(value)},
                key=str.casefold,
            )
        time.sleep(0.5)
    raise RuntimeError("Timed out before Windchill loaded the complete product catalog")


def refresh_product_workbook(environment):
    selected = set_environment(environment)
    if not selected.get("success"):
        raise RuntimeError(selected.get("message") or "Could not select environment")

    steps = [f"Loading products from {environment} Windchill..."]
    products = discover_products(build_driver())
    if not products:
        raise RuntimeError("Windchill returned no products; the workbook was not changed")

    workbook = load_workbook(CONFIG_PATH)
    try:
        sheet = workbook["Products"]
        if sheet.max_row > 1:
            sheet.delete_rows(2, sheet.max_row - 1)
        for product in products:
            sheet.append([product])
        workbook.save(CONFIG_PATH)
    finally:
        workbook.close()

    _load.cache_clear()
    steps.append(f"Discovered {len(products)} product(s) in the full product list.")
    return products, steps


def main():
    parser = ArgumentParser(description="Refresh windchill_dropdowns.xlsx products")
    parser.add_argument("environment", choices=("QA", "TEST", "DEVA"))
    args = parser.parse_args()
    products, steps = refresh_product_workbook(args.environment)
    for step in steps:
        print(step)
    print(f"Saved {len(products)} products to {CONFIG_PATH}")


if __name__ == "__main__":
    main()
