import { Domain } from "@web/core/domain";
import { patch } from "@web/core/utils/patch";
import { RelationalModel } from "@web/model/relational_model/relational_model";
import { extractInfoFromGroupData } from "@web/model/relational_model/utils";
import { orderByToString } from "@web/search/utils/order_by";
import { session } from "@web/session";
import { ListController } from "@web/views/list/list_controller";
import { ListRenderer } from "@web/views/list/list_renderer";

/**
 * A list grouped by a many2one to a hierarchical model (product categories...)
 * is loaded one tree level at a time by `web_read_group_tree`. Each level is a
 * grouped list config with the same single groupBy:
 *  - a "node" group per child category; its list is the next level
 *    (`groupTreeParentId` = the category);
 *  - a "direct" group holding the records set on the parent category itself,
 *    rendered as plain rows below the child categories.
 * `groupTreeDepth` keeps the indentation of each level.
 *
 * 18: the server returns one level in the `read_group` format; every opened
 * group is then loaded by its own list config, as the standard grouped list
 * does (web relational_model.js:464-474).
 */
patch(RelationalModel.prototype, {
    setup(params) {
        super.setup(...arguments);
        this.groupTree = Boolean(params.groupTree);
    },

    _isGroupTree(config) {
        if (!this.groupTree || this.orm.isSample || config.groupBy.length !== 1) {
            return false;
        }
        const field = config.fields[config.groupBy[0]];
        return (
            field?.type === "many2one" &&
            (session.group_tree_models || []).includes(field.relation)
        );
    },

    async _loadGroupedList(config) {
        if (!this._isGroupTree(config)) {
            return super._loadGroupedList(...arguments);
        }
        config.offset = config.offset || 0;
        config.limit =
            config.limit || this.initialGroupsLimit || this.constructor.DEFAULT_GROUP_LIMIT;
        config.groups = config.groups || {};
        const groupByFieldName = config.groupBy[0];
        // the same order and aggregates as `_loadGroupedList` and `_webReadGroup`
        // (web relational_model.js:376-381, 696-703)
        const orderBy = config.orderBy.filter(
            (o) =>
                o.name === groupByFieldName ||
                o.name === "__count" ||
                (o.name in config.activeFields && config.fields[o.name].aggregator !== undefined)
        );
        const aggregates = Object.values(config.fields)
            .filter(
                (field) =>
                    field.aggregator &&
                    field.name in config.activeFields &&
                    field.name !== groupByFieldName
            )
            .map((field) => `${field.name}:${field.aggregator}`);
        const { groups: groupsData, length } = await this.orm.call(
            config.resModel,
            "web_read_group_tree",
            [config.domain, aggregates, config.groupBy],
            {
                limit: config.limit !== Number.MAX_SAFE_INTEGER ? config.limit : undefined,
                offset: config.offset,
                orderby: orderByToString(orderBy),
                parent_id: config.groupTreeParentId || false,
                context: config.context,
            }
        );

        const depth = config.groupTreeDepth || 0;
        const commonConfig = {
            resModel: config.resModel,
            fields: config.fields,
            activeFields: config.activeFields,
        };
        const groups = [];
        const proms = [];
        for (const groupData of groupsData) {
            const group = extractInfoFromGroupData(groupData, config.groupBy, config.fields);
            const isDirect = groupData.__tree === "direct";
            if (!config.groups[group.value]) {
                config.groups[group.value] = {
                    ...commonConfig,
                    groupByFieldName,
                    // a category opens on click; the records set on the opened
                    // category (or without one) are shown at once
                    isFolded: !isDirect,
                    extraDomain: false,
                    value: group.value,
                    list: {
                        ...commonConfig,
                        groupBy: isDirect ? [] : config.groupBy,
                    },
                };
            }
            const groupConfig = config.groups[group.value];
            groupConfig.groupTreeDepth = depth;
            groupConfig.isGroupTreeDirect = isDirect;
            if (!isDirect) {
                groupConfig.list.groupTreeParentId = group.value;
                groupConfig.list.groupTreeDepth = depth + 1;
            }
            groupConfig.list.orderBy = config.orderBy;
            groupConfig.initialDomain = group.domain;
            groupConfig.list.domain = groupConfig.extraDomain
                ? Domain.and([group.domain, groupConfig.extraDomain]).toList()
                : group.domain;
            const context = {
                ...config.context,
                [`default_${groupByFieldName}`]: group.serverValue,
            };
            groupConfig.list.context = context;
            groupConfig.context = context;
            if (isDirect) {
                group.records = [];
            } else {
                group.groups = [];
            }
            if (!groupConfig.isFolded && group.count > 0) {
                proms.push(
                    this._loadData(groupConfig.list).then((response) => {
                        if (isDirect) {
                            group.records = response ? response.records : [];
                        } else {
                            group.groups = response ? response.groups : [];
                            group.length = response ? response.length : 0;
                        }
                    })
                );
            }
            groups.push(group);
        }
        await Promise.all(proms);
        return { groups, length };
    },
});

patch(ListController.prototype, {
    get modelParams() {
        return { ...super.modelParams, groupTree: true };
    },
});

patch(ListRenderer.prototype, {
    getGroupLevel(group) {
        if (group.config.groupTreeDepth !== undefined) {
            return this.props.list.groupBy.length - 1 + group.config.groupTreeDepth;
        }
        return super.getGroupLevel(group);
    },

    /**
     * Records set on the opened category itself are rows without a group header
     * (the parent's header already names the category); when they need a pager,
     * it gets a row of its own.
     */
    isGroupTreeDirect(group) {
        return Boolean(group.config.isGroupTreeDirect);
    },

    getGroupTreeRowLevel(group) {
        if (!group?.config.isGroupTreeDirect) {
            return undefined;
        }
        return this.getGroupLevel(group) || undefined;
    },
});
