"""Local catalogs shared by the marketplace and the site assistant."""


import json

from flask import current_app

from agriconnect.settings import PROJECT_ROOT


def read_catalog(name):
    with (PROJECT_ROOT / name).open(encoding='utf-8') as catalog:
        return json.load(catalog)


def catalog_products(name):
    data = read_catalog(name)
    return data.get('products', []) if isinstance(data, dict) else data


def assistant_catalog():
    for file in ('products.json', 'farm_product.json'):
        try:
            products = catalog_products(file)
        except (OSError, ValueError):
            current_app.logger.warning('A marketplace catalog is unavailable to the assistant')
            continue
        if isinstance(products, list):
            yield from products
