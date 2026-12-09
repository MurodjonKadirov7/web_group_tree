# -*- coding: utf-8 -*-
from collections import defaultdict
from numbers import Number

from odoo import api, models
from odoo.osv import expression

# Hierarchical models shown as a tree when a list is grouped by a field
# pointing to them. Any other hierarchical model joins with a class attribute
# ``_group_tree = True``.
GROUP_TREE_MODELS = ("product.category",)


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def _group_tree_models(self):
        return sorted(
            name
            for name, model_class in self.env.registry.items()
            if model_class._parent_store
            and (
                name in GROUP_TREE_MODELS or getattr(model_class, "_group_tree", False)
            )
        )

    @api.model
    @api.readonly
    def web_read_group_tree(
        self,
        domain,
        fields,
        groupby,
        limit=None,
        offset=0,
        orderby=False,
        *,
        parent_id=False,
    ):
        """Load one level of a list grouped by a hierarchical many2one as a tree.

        Same arguments as :meth:`web_read_group` (18: web/models/models.py:269) and
        the same group format as :meth:`read_group`, for a single groupby whose
        comodel is in :meth:`_group_tree_models`. The level under ``parent_id``
        (the top level when False) is made of:

        * a group per child category that has records in its branch, counting
          and aggregating the whole branch (``'__tree': 'node'``), followed by
        * a group of the records set on ``parent_id`` itself - or without any
          category on the top level (``'__tree': 'direct'``).

        In 18 the list loads every opened group itself, by its ``__domain``
        (web relational_model.js:464-474): a node opens as the next level of
        the tree, the direct group as plain records.
        """
        field = self._fields[groupby[0]] if len(groupby) == 1 else None
        if (
            not field
            or field.type != "many2one"
            or field.comodel_name not in self._group_tree_models()
        ):
            raise ValueError(f"Cannot group {self._name} by {groupby!r} as a tree")

        domain = list(domain or [])
        parent = (
            self.env[field.comodel_name]
            .browse(parent_id)
            .sudo()
            .with_context(active_test=False)
        )
        prefix = parent.parent_path or ""

        # records per child of ``parent``: the child is the first category of
        # each record's category path after the parent's own path
        branch_counts = defaultdict(int)
        direct_count = 0
        for category, count in self._read_group(domain, [field.name], ["__count"]):
            if not category or category.id == parent.id:
                direct_count += count
                continue
            path = category.sudo().parent_path or ""
            if path.startswith(prefix):
                branch_counts[int(path[len(prefix) :].split("/", 1)[0])] += count

        children = parent.search([("id", "in", list(branch_counts))])
        rows = []
        for child in children:
            row = self._web_read_group_tree_row(
                domain, fields, [(field.name, "child_of", child.id)]
            )
            row.update(
                {
                    field.name: (child.id, self._group_tree_label(child)),
                    "__tree": "node",
                }
            )
            rows.append(row)
        self._web_read_group_tree_sort(rows, field, orderby)

        if direct_count:
            row = self._web_read_group_tree_row(
                domain, fields, [(field.name, "=", parent.id or False)]
            )
            # no header of its own: the list shows these records under the parent's
            row.update(
                {
                    field.name: (parent.id, self._group_tree_label(parent))
                    if parent
                    else False,
                    "__tree": "direct",
                }
            )
            rows.append(row)

        length = len(rows)
        rows = rows[offset : offset + limit] if limit else rows[offset:]
        return {"groups": rows, "length": length}

    def _web_read_group_tree_row(self, domain, fields, extra_domain):
        # 18: a read_group without groupby gives one row in the web format:
        # ``__count`` and the aggregates under the field names (models.py:2806)
        group_domain = expression.AND([domain, extra_domain])
        row = self.read_group(group_domain, fields, [], lazy=False)[0]
        row["__domain"] = group_domain
        return row

    @api.model
    def _group_tree_label(self, category):
        # the tree already shows the path: a group is named after the category alone
        return category.name if "name" in category._fields else category.display_name

    def _web_read_group_tree_sort(self, rows, field, orderby):
        """Rows come in the order of the categories; a list sorted by the
        count or by an aggregated column sorts the groups by that value."""
        first = (orderby or "").split(",")[0].split()
        if not first:
            return
        fname, descending = first[0], len(first) > 1 and first[1].upper() == "DESC"
        if fname == field.name:
            if descending:
                rows.reverse()
            return
        if fname != "__count" and fname not in self._fields:
            return
        if all(isinstance(row.get(fname) or 0, Number) for row in rows):
            rows.sort(key=lambda row: row.get(fname) or 0, reverse=descending)
