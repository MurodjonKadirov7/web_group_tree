# Tree Grouping in Lists

A free Odoo 18 module: a list grouped by a hierarchical category, such as
*Product Category*, opens as a category tree instead of a flat list of paths.

![Tree Grouping in Lists](web_group_tree/static/description/banner.png)

Standard Odoo gives one flat group per category, named after its full path:
`All`, `All / Saleable`, `All / Saleable / Office`... A parent and its children
sit side by side, and the parent only counts the records set on it directly.

With this module the same grouping is a tree:

- the first level shows the top categories, each counting and summing the
  records of its whole branch;
- opening a category shows its sub-categories the same way, then the records
  set directly on that category, indented to their level;
- groups are named after the category alone (`Office`, not
  `All / Saleable / Office`); empty branches are hidden;
- sorting by the count or by a summed column still works, and opened branches
  stay open when the list is reloaded.

It applies to list views (kanban, pivot and graph keep the standard grouping)
when a field pointing to product categories is the last or only group-by
level, e.g. *Product Type > Product Category* gives a tree inside every
product type. A developer adds any other hierarchical model (`_parent_store`)
with the class attribute `_group_tree = True`.

- Odoo 18 Community and Enterprise; depends on `web` only.
- No new model, no setting, no view change.

## Installation

Download the module from Odoo Apps, copy the `web_group_tree` folder into a
directory on your `addons_path`, restart Odoo, update the Apps list and install
**Tree Grouping in Lists**.

## Usage

1. Open a list of products, e.g. **Sales > Products**, list view.
2. **Group By > Product Category**.
3. Click a category to open its sub-categories and records.

## License

LGPL-3. See [LICENSE](LICENSE).

## Author

[todoo.uz](https://todoo.uz)
