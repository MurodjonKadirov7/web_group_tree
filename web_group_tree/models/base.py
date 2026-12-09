# -*- coding: utf-8 -*-
from collections import defaultdict
from numbers import Number

from odoo import api, models
from odoo.fields import Domain

# Hierarchical models shown as a tree when a list is grouped by a field
# pointing to them. Any other hierarchical model joins with a class attribute
# ``_group_tree = True``.
GROUP_TREE_MODELS = ('product.category',)


class Base(models.AbstractModel):
    _inherit = 'base'

    @api.model
    def _group_tree_models(self):
        return sorted(
            name for name, model_class in self.env.registry.items()
            if model_class._parent_store
            and (name in GROUP_TREE_MODELS or getattr(model_class, '_group_tree', False))
        )

    @api.model
    @api.readonly
    def web_read_group_tree(
        self,
        domain,
        groupby,
        aggregates=(),
        limit=None,
        offset=0,
        order=None,
        *,
        parent_id=False,
        opening_info=None,
        unfold_read_specification=None,
        unfold_read_default_limit=80,
    ):
        """ Load one level of a list grouped by a hierarchical many2one as a tree.

        Same contract as :meth:`web_read_group`, for a single groupby whose
        comodel is in :meth:`_group_tree_models`. The level under ``parent_id``
        (the top level when False) is made of:

        * a group per child category that has records in its branch, counting
          and aggregating the whole branch (``'__tree': 'node'``), followed by
        * a group of the records set on ``parent_id`` itself - or without any
          category on the top level (``'__tree': 'direct'``). It is always
          opened: the list shows its records as plain rows.

        Opened children (``opening_info``) are loaded recursively into
        ``__groups``, so a reload keeps the open branches.
        """
        field = self._fields[groupby[0]] if len(groupby) == 1 else None
        if (
            not field or field.type != 'many2one'
            or field.comodel_name not in self._group_tree_models()
        ):
            raise ValueError(f"Cannot group {self._name} by {groupby!r} as a tree")

        aggregates = [spec for spec in aggregates if spec != '__count'] + ['__count']
        # same as web_read_group: a condition on active must also see archived records
        domain = Domain(domain)
        if any(cond.field_expr == self._active_name for cond in domain.iter_conditions()):
            domain &= Domain('active', 'in', [True, False])
        domain = domain.optimize(self)

        records_order = ', '.join(
            part.strip() for part in (order or '').split(',')
            if part.strip() and part.split()[0] not in (field.name, '__count')
        ) or None
        return self._web_read_group_tree_level(
            domain, field, aggregates, order, records_order,
            parent=self.env[field.comodel_name].browse(parent_id),
            limit=limit,
            offset=offset,
            opening_info=opening_info,
            read_spec=unfold_read_specification or {},
            read_limit=unfold_read_default_limit,
        )

    def _web_read_group_tree_level(
        self, domain, field, aggregates, order, records_order, *,
        parent, limit, offset, opening_info, read_spec, read_limit,
    ):
        parent = parent.sudo().with_context(active_test=False)
        prefix = parent.parent_path or ''

        # records per child of ``parent``: the child is the first category of
        # each record's category path after the parent's own path
        branch_counts = defaultdict(int)
        direct_count = 0
        for category, count in self._read_group(domain, [field.name], ['__count']):
            if not category or category.id == parent.id:
                direct_count += count
                continue
            path = category.sudo().parent_path or ''
            if path.startswith(prefix):
                branch_counts[int(path[len(prefix):].split('/', 1)[0])] += count

        children = parent.search([('id', 'in', list(branch_counts))])
        rows = []
        for child in children:
            row = self._web_read_group_tree_row(
                domain, aggregates, [(field.name, 'child_of', child.id)])
            row.update({
                field.name: (child.id, self._group_tree_label(child)),
                '__tree': 'node',
            })
            rows.append(row)
        self._web_read_group_tree_sort(rows, field, aggregates, order)

        if direct_count:
            row = self._web_read_group_tree_row(
                domain, aggregates, [(field.name, '=', parent.id or False)])
            # no header of its own: the list shows these records under the parent's
            row.update({
                field.name: (parent.id, self._group_tree_label(parent)) if parent else False,
                '__tree': 'direct',
            })
            rows.append(row)

        length = len(rows)
        rows = rows[offset:offset + limit] if limit else rows[offset:]

        opening = {info['value']: info for info in opening_info or ()}
        for row in rows:
            value = row[field.name][0] if row[field.name] else False
            info = opening.get(value)
            if row['__tree'] == 'node':
                if not info or info['folded']:
                    continue
                row['__groups'] = self._web_read_group_tree_level(
                    domain & Domain(row['__extra_domain']), field, aggregates, order, records_order,
                    parent=parent.browse(value),
                    limit=info.get('limit'),
                    offset=info.get('offset') or 0,
                    opening_info=info.get('groups'),
                    read_spec=read_spec,
                    read_limit=read_limit,
                )
            else:
                if info and info['folded']:
                    continue
                records_limit = info.get('limit') if info else read_limit
                records_offset = info.get('offset') or 0 if info else 0
                if records_offset and records_offset >= row['__count']:
                    row['__offset'] = records_offset = 0
                records = self.search(
                    domain & Domain(row['__extra_domain']),
                    order=records_order, limit=records_limit, offset=records_offset,
                )
                row['__records'] = records.web_read(read_spec)
        return {'groups': rows, 'length': length}

    def _web_read_group_tree_row(self, domain, aggregates, extra_domain):
        row = self.formatted_read_group(domain & Domain(extra_domain), [], aggregates)[0]
        row['__extra_domain'] = extra_domain
        return row

    @api.model
    def _group_tree_label(self, category):
        # the tree already shows the path: a group is named after the category alone
        return category.name if 'name' in category._fields else category.display_name

    def _web_read_group_tree_sort(self, rows, field, aggregates, order):
        """ Rows come in the order of the categories; a list sorted by the
        count or by an aggregated column sorts the groups by that value. """
        first = (order or '').split(',')[0].split()
        if not first:
            return
        fname, descending = first[0], len(first) > 1 and first[1].upper() == 'DESC'
        if fname == field.name:
            if descending:
                rows.reverse()
            return
        key = '__count' if fname == '__count' else next(
            (spec for spec in aggregates if spec.split(':')[0] == fname), None)
        if key and all(isinstance(row.get(key) or 0, Number) for row in rows):
            rows.sort(key=lambda row: row.get(key) or 0, reverse=descending)
