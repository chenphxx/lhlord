export type Cardinality = "one" | "many";
export type RelationDirection = "outgoing" | "incoming";
export type WorldTier = "small" | "large" | "immortal" | "upper";


export interface GameWorld
{
    id: string;
    tier: WorldTier;
    name: string;
    created_at: string;
}


export interface EntityTypeDefinition
{
    id: string;
    name: string;
    group: string;
    group_name: string;
    default_icon: string;
    icons: string[];
}


export interface RelationPreset
{
    key: string;
    source_type: string;
    target_type: string;
    label: string;
    inverse_label: string;
    cardinality: Cardinality;
}


export interface Catalog
{
    version: number;
    types: EntityTypeDefinition[];
    relation_presets: RelationPreset[];
}


export interface CustomField
{
    key: string;
    value: string;
}


export interface RelatedCard
{
    id: string;
    card_type: string;
    name: string;
    icon: string;
}


export interface CardRelation
{
    id: string;
    preset_key: string | null;
    label: string;
    inverse_label: string;
    direction: RelationDirection;
    cardinality: Cardinality;
    related_card: RelatedCard;
}


export interface Card
{
    id: string;
    world_id: string;
    card_type: string;
    name: string;
    icon: string;
    summary: string;
    custom_fields: CustomField[];
    relations: CardRelation[];
    created_at: string;
    updated_at: string;
}


export interface CustomFieldDefinition
{
    key: string;
    position: number;
}


export interface CustomRelationDefinition
{
    forward_label: string;
    inverse_label: string;
    position: number;
}


export interface CardTypeSchema
{
    card_type: string;
    custom_fields: CustomFieldDefinition[];
    custom_relations: CustomRelationDefinition[];
}


export interface LinkedCardDraft
{
    card_type: string;
    name: string;
    icon: string;
    summary: string;
    custom_fields: CustomField[];
}


export interface RelationInput
{
    preset_key?: string;
    target_card_id?: string;
    new_target?: LinkedCardDraft;
    target_type?: string;
    label?: string;
    inverse_label?: string;
}


export interface CardWritePayload
{
    world_id?: string;
    card_type?: string;
    name?: string;
    icon?: string;
    summary?: string;
    custom_fields?: CustomField[];
    relations?: RelationInput[];
    removed_field_keys?: string[];
    removed_custom_relations?: {
        forward_label: string;
        inverse_label: string;
    }[];
}


export interface DailyVisitStat
{
    day: string;
    visitors: number;
    views: number;
}


export interface PageVisitStat
{
    card_type: string;
    visitors: number;
    views: number;
}


export interface RecentVisit
{
    id: string;
    visitor_id: string;
    ip_address: string;
    card_type: string;
    visited_at: string;
}


export interface VisitorStats
{
    total_visitors: number;
    today_visitors: number;
    total_views: number;
    today_views: number;
    daily: DailyVisitStat[];
    pages: PageVisitStat[];
    recent: RecentVisit[];
}


export interface FieldChange
{
    field: string;
    before: string | null;
    after: string | null;
}


export interface OperationLogEntry
{
    id: string;
    action: string;
    entity_type: string | null;
    entity_id: string | null;
    summary: string;
    details: {
        changes?: FieldChange[];
        [key: string]: unknown;
    };
    created_at: string;
}


export interface OperationActionStat
{
    action: string;
    count: number;
}


export interface OperationStats
{
    total: number;
    today: number;
    actions: OperationActionStat[];
    recent: OperationLogEntry[];
}


export interface StatsSummary
{
    visitors: VisitorStats;
    operations: OperationStats;
}
