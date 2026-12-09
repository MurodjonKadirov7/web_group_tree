# Copyright todoo.uz. License LGPL-3.
{
    "name": "Tree Grouping in List View | Group by Category Hierarchy",
    "version": "20.0.1.1.0",
    "category": "Extra Tools",
    "summary": "Group by category as a tree in list views: product categories grouped as a hierarchy "
    "with subcategories, branch counts and subtotals instead of a flat list of category "
    "paths; nested group by parent category",
    "description": """
Tree Grouping in Lists
======================
Grouping a list by a field such as *Product Category* gives, in standard Odoo,
one flat group per category, each named after its full path: ``All``,
``All / Saleable``, ``All / Saleable / Office``... A parent and its children
sit side by side, and the parent only counts the records set on it directly.

With this module the same grouping opens as a tree:

* the first level shows the top categories (those without a parent), each
  counting - and summing - the records of its whole branch;
* records without a category are listed as plain rows after them;
* opening a category shows its sub-categories the same way, then the records
  set directly on that category.

Groups are named after the category itself (``Office``, not
``All / Saleable / Office``), since the tree already shows the path. Empty
branches are hidden, sorting by a column or by the count still works, and the
opened branches stay open when the list is reloaded.

Where it applies
----------------
* list views only - kanban, pivot and graph keep the standard grouping;
* when the hierarchical field is the last (or only) grouping level, e.g.
  *Product Type > Product Category* gives a tree inside every product type;
* fields pointing to product categories, e.g. the product lists and the list
  view of the Sales Analysis;
* any other hierarchical model (``_parent_store``) joins with a class
  attribute ``_group_tree = True`` - stock locations, departments...
""",
    "author": "todoo.uz",
    "website": "https://todoo.uz",
    "support": "info@todoo.uz",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": [
        "web",
    ],
    "assets": {
        "web.assets_backend": [
            "web_group_tree/static/src/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
