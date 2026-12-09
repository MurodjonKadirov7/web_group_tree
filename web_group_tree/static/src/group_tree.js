import { Domain } from "@web/core/domain";
import { pick } from "@web/core/utils/objects";
import { patch } from "@web/core/utils/patch";
import { RelationalModel } from "@web/model/relational_model/relational_model";
import {
    extractInfoFromGroupData,
    getAggregateSpecifications,
    getBasicEvalContext,
    getFieldsSpec,
    getGroupServerValue,
} from "@web/model/relational_model/utils";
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
 */

/** Same as the opening info of `_webReadGroup`, for the configs of a tree level. */
function getOpeningInfo(groups) {
    return Object.values(groups || {}).map((group) => {
        const value = getGroupServerValue(group.fields[group.groupByFieldName], group.value);
        if (group.isFolded) {
            return { value, folded: true };
        }
        return {
            value,
            folded: false,
            limit: group.list.limit,
            offset: group.list.offset,
            groups: group.list.groups && getOpeningInfo(group.list.groups),
        };
    });
}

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

    async _loadGroupedList(config, cache) {
        if (!this._isGroupTree(config)) {
            return super._loadGroupedList(...arguments);
        }
        config.offset = config.offset || 0;
        config.limit =
            config.limit || this.initialGroupsLimit || this.constructor.DEFAULT_GROUP_LIMIT;
        config.groups = config.groups || {};
        const aggregates = getAggregateSpecifications(
            pick(config.fields, ...config.fieldsToAggregate)
        );
        const response = await this.orm.call(
            config.resModel,
            "web_read_group_tree",
            [config.domain, config.groupBy, aggregates],
            {
                limit: config.limit !== Number.MAX_SAFE_INTEGER ? config.limit : undefined,
                offset: config.offset,
                order: orderByToString(config.orderBy),
                parent_id: config.groupTreeParentId || false,
                opening_info: getOpeningInfo(config.groups),
                unfold_read_specification: getFieldsSpec(
                    config.activeFields,
                    config.fields,
                    getBasicEvalContext(config)
                ),
                unfold_read_default_limit: this.initialLimit,
                context: config.context,
            }
        );
        return this._postprocessGroupTree(config, response);
    },

    async _postprocessGroupTree(config, { groups, length }) {
        const groupByFieldName = config.groupBy[0];
        const depth = config.groupTreeDepth || 0;
        const commonConfig = {
            resModel: config.resModel,
            fields: config.fields,
            activeFields: config.activeFields,
            fieldsToAggregate: config.fieldsToAggregate,
            offset: 0,
        };
        const result = [];
        for (const groupData of groups) {
            const group = extractInfoFromGroupData(
                groupData,
                config.groupBy,
                config.fields,
                config.domain
            );
            const isDirect = groupData.__tree === "direct";
            if (!config.groups[group.value]) {
                config.groups[group.value] = {
                    ...commonConfig,
                    groupByFieldName,
                    extraDomain: false,
                    value: group.value,
                    list: {
                        ...commonConfig,
                        groupBy: isDirect ? [] : config.groupBy,
                        groups: {},
                        limit: isDirect
                            ? this.initialLimit
                            : this.initialGroupsLimit || this.constructor.DEFAULT_GROUP_LIMIT,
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
                groupConfig.isFolded = !("__records" in groupData);
                group.records = groupConfig.isFolded ? [] : groupData.__records;
            } else {
                groupConfig.isFolded = !("__groups" in groupData);
                if (groupConfig.isFolded) {
                    group.groups = [];
                } else {
                    const level = await this._postprocessGroupTree(
                        groupConfig.list,
                        groupData.__groups
                    );
                    group.groups = level.groups;
                    group.length = level.length;
                }
            }
            if (Object.hasOwn(groupData, "__offset")) {
                groupConfig.list.offset = groupData.__offset;
            }
            result.push(group);
        }
        return { groups: result, length };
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
