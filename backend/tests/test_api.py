"""API behavior tests for card CRUD and relationships."""

from io import BytesIO
import json
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import hash_password, sync_admin_account, verify_password
from app.models import AdminAccount, Card, CardRelation
from app.seed import seed_database
from app.worlds import DEFAULT_SMALL_WORLD_ID


def create_card(
    client: TestClient,
    card_type: str,
    name: str,
    icon: str,
    custom_fields: list[dict[str, str]] | None = None,
    relations: list[dict[str, object]] | None = None,
    world_id: str | None = None
) -> dict[str, object]:
    """
    @brief Create a card through the public API

    @return Created card JSON
    """

    response = client.post(
        "/api/cards",
        json={
            **({"world_id": world_id} if world_id else {}),
            "card_type": card_type,
            "name": name,
            "icon": icon,
            "summary": f"{name}的简介",
            "custom_fields": custom_fields or [],
            "relations": relations or []
        }
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_catalog_has_fixed_types_and_icon_pools(
    client: TestClient
) -> None:
    """
    @brief Verify the public metadata contract
    """

    response = client.get("/api/catalog")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["types"]) == 32
    assert len(payload["relation_presets"]) == 17

    type_by_id = {
        entity_type["id"]: entity_type
        for entity_type in payload["types"]
    }
    assert len(type_by_id["race"]["icons"]) == 6
    assert len(type_by_id["item"]["icons"]) == 14
    assert type_by_id["character"]["default_icon"] == "character/player.svg"
    assert type_by_id["cultivation"]["name"] == "修炼"
    assert type_by_id["metal"]["default_icon"] == "element/metal.svg"
    assert type_by_id["spirit_field"]["name"] == "灵田"


def test_worlds_include_four_tiers_and_allow_new_small_worlds(
    client: TestClient
) -> None:
    """
    @brief Verify world metadata and small-world creation
    """

    response = client.get("/api/worlds")
    assert response.status_code == 200
    worlds = response.json()["items"]
    assert [world["tier"] for world in worlds] == [
        "small",
        "large",
        "immortal",
        "upper"
    ]

    created = client.post(
        "/api/worlds",
        json={
            "tier": "small",
            "name": "云海界"
        }
    )
    assert created.status_code == 201, created.text
    assert created.json()["tier"] == "small"
    assert created.json()["name"] == "云海界"

    renamed = client.patch(
        f"/api/worlds/{created.json()['id']}",
        json={"name": "云海新界"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "云海新界"
    assert renamed.json()["tier"] == "small"

    duplicate = client.post(
        "/api/worlds",
        json={
            "tier": "small",
            "name": "云海新界"
        }
    )
    assert duplicate.status_code == 409

    duplicate_rename = client.patch(
        f"/api/worlds/{created.json()['id']}",
        json={"name": "青岚小世界"}
    )
    assert duplicate_rename.status_code == 409

    blank_name = client.patch(
        f"/api/worlds/{created.json()['id']}",
        json={"name": "   "}
    )
    assert blank_name.status_code == 422

    invalid_tier = client.post(
        "/api/worlds",
        json={
            "tier": "large",
            "name": "新的大世界"
        }
    )
    assert invalid_tier.status_code == 422


def test_cards_and_category_fields_are_isolated_by_world(
    client: TestClient
) -> None:
    """
    @brief Verify cards and category schemas do not leak across worlds
    """

    worlds = client.get("/api/worlds").json()["items"]
    large_world_id = next(
        world["id"]
        for world in worlds
        if world["tier"] == "large"
    )
    create_card(
        client,
        "character",
        "青岚行者",
        "character/player.svg",
        custom_fields=[
            {
                "key": "小世界境界",
                "value": "炼气"
            }
        ]
    )
    large_card = create_card(
        client,
        "character",
        "玄天来客",
        "character/player.svg",
        world_id=large_world_id
    )

    small_cards = client.get(
        "/api/cards",
        params={
            "type": "character",
            "world_id": str(DEFAULT_SMALL_WORLD_ID)
        }
    ).json()["items"]
    large_cards = client.get(
        "/api/cards",
        params={
            "type": "character",
            "world_id": large_world_id
        }
    ).json()["items"]
    assert [card["name"] for card in small_cards] == ["青岚行者"]
    assert [card["name"] for card in large_cards] == ["玄天来客"]
    assert large_card["world_id"] == large_world_id

    small_schema = client.get(
        "/api/card-types/character/schema",
        params={"world_id": str(DEFAULT_SMALL_WORLD_ID)}
    ).json()
    large_schema = client.get(
        "/api/card-types/character/schema",
        params={"world_id": large_world_id}
    ).json()
    assert "小世界境界" in {
        field["key"]
        for field in small_schema["custom_fields"]
    }
    assert "小世界境界" not in {
        field["key"]
        for field in large_schema["custom_fields"]
    }


def test_create_nested_cards_and_expose_reverse_relationships(
    client: TestClient
) -> None:
    """
    @brief Verify atomic nested creation and reverse relationship views
    """

    sect = create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )
    character = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg",
        custom_fields=[
            {
                "key": "境界",
                "value": "炼气后期"
            },
            {
                "key": "灵根",
                "value": "木火双灵根"
            }
        ],
        relations=[
            {
                "preset_key": "character_race",
                "new_target": {
                    "card_type": "race",
                    "name": "人族",
                    "icon": "character/race-human.svg",
                    "summary": "生于凡尘",
                    "custom_fields": []
                }
            },
            {
                "preset_key": "character_sect",
                "target_card_id": sect["id"],
                "target_type": "sect"
            }
        ]
    )

    assert [
        field["key"]
        for field in character["custom_fields"]
    ] == [
        "境界",
        "灵根"
    ]

    sect_response = client.get(
        "/api/cards",
        params={"type": "sect"}
    )
    sect_card = sect_response.json()["items"][0]
    assert sect_card["relations"][0]["label"] == "宗门成员"
    assert sect_card["relations"][0]["related_card"]["name"] == "林昭"

    race_response = client.get(
        "/api/cards",
        params={"type": "race"}
    )
    race_card = race_response.json()["items"][0]
    assert race_card["name"] == "人族"
    assert race_card["relations"][0]["label"] == "该族角色"


def test_rejects_invalid_icons_and_rolls_back_nested_cards(
    client: TestClient
) -> None:
    """
    @brief Verify validation runs in the same transaction as nested creation
    """

    response = client.post(
        "/api/cards",
        json={
            "card_type": "character",
            "name": "无效修士",
            "icon": "character/player.svg",
            "summary": "",
            "custom_fields": [],
            "relations": [
                {
                    "preset_key": "character_race",
                    "new_target": {
                        "card_type": "race",
                        "name": "错族",
                        "icon": "item/pill.svg",
                        "summary": "",
                        "custom_fields": []
                    }
                }
            ]
        }
    )

    assert response.status_code == 422
    character_response = client.get(
        "/api/cards",
        params={"type": "character"}
    )
    race_response = client.get(
        "/api/cards",
        params={"type": "race"}
    )
    assert character_response.json()["items"] == []
    assert race_response.json()["items"] == []


def test_rejects_single_relationship_conflicts_and_duplicates(
    client: TestClient
) -> None:
    """
    @brief Verify cardinality, target type, and duplicate checks
    """

    first_sect = create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )
    second_sect = create_card(
        client,
        "sect",
        "玄月宗",
        "organization/sect.svg"
    )
    character = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg"
    )

    duplicate_response = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "relations": [
                {
                    "preset_key": "character_sect",
                    "target_card_id": first_sect["id"]
                },
                {
                    "preset_key": "character_sect",
                    "target_card_id": first_sect["id"]
                }
            ]
        }
    )
    assert duplicate_response.status_code == 422

    conflict_response = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "relations": [
                {
                    "preset_key": "character_sect",
                    "target_card_id": first_sect["id"]
                },
                {
                    "preset_key": "character_sect",
                    "target_card_id": second_sect["id"]
                }
            ]
        }
    )
    assert conflict_response.status_code == 422
    assert "只能关联一个对象" in conflict_response.json()["detail"]

    wrong_type_response = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "relations": [
                {
                    "preset_key": "character_sect",
                    "target_card_id": character["id"]
                }
            ]
        }
    )
    assert wrong_type_response.status_code == 422


def test_update_and_delete_cascade_relationships(
    client: TestClient
) -> None:
    """
    @brief Verify update replacement and target deletion cleanup
    """

    race = create_card(
        client,
        "race",
        "人族",
        "character/race-human.svg"
    )
    character = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg",
        relations=[
            {
                "preset_key": "character_race",
                "target_card_id": race["id"]
            }
        ]
    )

    update_response = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "name": "林昭之",
            "relations": []
        }
    )
    assert update_response.status_code == 200
    assert update_response.json()["name"] == "林昭之"
    assert update_response.json()["relations"] == []

    second_update = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "relations": [
                {
                    "preset_key": "character_race",
                    "target_card_id": race["id"]
                }
            ]
        }
    )
    assert second_update.status_code == 200

    delete_response = client.delete(f"/api/cards/{race['id']}")
    assert delete_response.status_code == 204

    character_response = client.get(
        f"/api/cards/{character['id']}"
    )
    assert character_response.status_code == 200
    assert character_response.json()["relations"] == []


def test_custom_relationship_exposes_inverse_label(
    client: TestClient
) -> None:
    """
    @brief Verify custom relationships can target another type and render backward
    """

    item = create_card(
        client,
        "item",
        "青锋剑",
        "item/weapon.svg"
    )
    character = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg"
    )

    response = client.patch(
        f"/api/cards/{character['id']}",
        json={
            "relations": [
                {
                    "target_card_id": item["id"],
                    "target_type": "item",
                    "label": "本命法器",
                    "inverse_label": "祭炼者"
                }
            ]
        }
    )
    assert response.status_code == 200
    assert response.json()["relations"][0]["label"] == "本命法器"

    item_response = client.get(
        f"/api/cards/{item['id']}"
    )
    assert item_response.status_code == 200
    relation = item_response.json()["relations"][0]
    assert relation["direction"] == "incoming"
    assert relation["label"] == "祭炼者"
    assert relation["related_card"]["name"] == "林昭"


def test_seed_is_idempotent(
    database: Session
) -> None:
    """
    @brief Verify seed data only appears once
    """

    assert seed_database(database) is True
    assert seed_database(database) is False

    card_count = database.scalar(
        select(func.count(Card.id))
    )
    relation_count = database.scalar(
        select(func.count(CardRelation.id))
    )
    assert card_count == 3
    assert relation_count == 2


def test_login_and_protected_routes(
    unauthenticated_client: TestClient
) -> None:
    """
    @brief Verify public and protected authentication behavior
    """

    assert unauthenticated_client.get("/api/health").status_code == 200
    assert unauthenticated_client.get("/api/catalog").status_code == 401

    wrong_login = unauthenticated_client.post(
        "/api/auth/login",
        json={
            "username": "admin",
            "password": "wrong-password"
        }
    )
    assert wrong_login.status_code == 401

    login_response = unauthenticated_client.post(
        "/api/auth/login",
        json={
            "username": "admin",
            "password": "77777777"
        }
    )
    assert login_response.status_code == 200
    payload = login_response.json()
    headers = {
        "Authorization": f"Bearer {payload['access_token']}"
    }
    catalog_response = unauthenticated_client.get(
        "/api/catalog",
        headers=headers
    )
    assert catalog_response.status_code == 200

    me_response = unauthenticated_client.get(
        "/api/auth/me",
        headers=headers
    )
    assert me_response.status_code == 200
    assert me_response.json()["username"] == "admin"


def test_startup_sync_restores_configured_password(
    database: Session
) -> None:
    """
    @brief Verify environment credentials update the persisted administrator
    """

    admin = database.get(AdminAccount, 1)
    assert admin is not None
    admin.password_hash = hash_password("old-password")
    database.commit()

    synced = sync_admin_account(database)
    assert synced.username == "admin"
    assert verify_password("77777777", synced.password_hash)


def test_export_and_import_archive_round_trip(
    client: TestClient
) -> None:
    """
    @brief Verify all cards, relationships and navigation settings survive a ZIP round trip
    """

    race = create_card(
        client,
        "race",
        "人族",
        "character/race-human.svg"
    )
    sect = create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )
    character = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg",
        relations=[
            {
                "preset_key": "character_race",
                "target_card_id": race["id"]
            },
            {
                "preset_key": "character_sect",
                "target_card_id": sect["id"]
            }
        ]
    )
    nav_layout = {
        "primary": [
            "sect",
            "race",
            "character"
        ],
        "other": [
            "cave"
        ]
    }

    export_response = client.post(
        "/api/export",
        json={"nav_layout": nav_layout}
    )
    assert export_response.status_code == 200
    assert export_response.headers["content-type"] == "application/zip"
    assert "attachment" in export_response.headers["content-disposition"]

    with zipfile.ZipFile(BytesIO(export_response.content)) as archive:
        assert set(archive.namelist()) == {
            "manifest.json",
            "cards.json",
            "ui-settings.json",
            "analytics.json",
            "card-schemas.json",
            "worlds.json"
        }
        cards_document = json.loads(archive.read("cards.json"))
        assert len(cards_document["cards"]) == 3
        worlds_document = json.loads(archive.read("worlds.json"))
        assert len(worlds_document["worlds"]) == 4

    create_card(
        client,
        "spell",
        "临时术法",
        "cultivation/spell.svg"
    )

    import_response = client.post(
        "/api/import",
        content=export_response.content,
        headers={"Content-Type": "application/zip"}
    )
    assert import_response.status_code == 200, import_response.text
    assert import_response.json()["imported_cards"] == 3
    assert import_response.json()["imported_relations"] == 2
    assert import_response.json()["imported_worlds"] == 4
    assert import_response.json()["nav_layout"] == nav_layout

    spell_response = client.get(
        "/api/cards",
        params={"type": "spell"}
    )
    assert spell_response.json()["items"] == []

    character_response = client.get(
        f"/api/cards/{character['id']}"
    )
    assert character_response.status_code == 200
    assert {
        relation["related_card"]["name"]
        for relation in character_response.json()["relations"]
    } == {
        "人族",
        "青云宗"
    }


def test_invalid_archive_does_not_change_existing_data(
    client: TestClient
) -> None:
    """
    @brief Verify malformed imports are rejected before deleting current cards
    """

    create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )

    response = client.post(
        "/api/import",
        content=b"not-a-zip",
        headers={"Content-Type": "application/zip"}
    )

    assert response.status_code == 422
    sect_response = client.get(
        "/api/cards",
        params={"type": "sect"}
    )
    assert len(sect_response.json()["items"]) == 1


def test_visitor_and_operation_statistics(
    client: TestClient
) -> None:
    """
    @brief Verify unique visitors and mutation logs are aggregated
    """

    first_visitor = "visitor-alpha-01"
    second_visitor = "visitor-bravo-02"

    for visitor_id in [
        first_visitor,
        first_visitor,
        second_visitor
    ]:
        response = client.post(
            "/api/visits",
            json={
                "visitor_id": visitor_id,
                "card_type": "sect"
            }
        )
        assert response.status_code == 200

    visitor_stats = response.json()
    assert visitor_stats["total_visitors"] == 2
    assert visitor_stats["today_visitors"] == 2
    assert visitor_stats["total_views"] == 3
    assert visitor_stats["today_views"] == 3
    assert len(visitor_stats["daily"]) == 7
    assert visitor_stats["recent"][0]["ip_address"]

    card = create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )
    update_response = client.patch(
        f"/api/cards/{card['id']}",
        json={"name": "青云仙宗"}
    )
    assert update_response.status_code == 200
    delete_response = client.delete(
        f"/api/cards/{card['id']}"
    )
    assert delete_response.status_code == 204

    stats_response = client.get(
        "/api/stats",
        params={"operation_limit": 10}
    )
    assert stats_response.status_code == 200
    stats = stats_response.json()
    assert stats["operations"]["total"] == 3
    assert stats["operations"]["today"] == 3
    assert [
        operation["action"]
        for operation in stats["operations"]["recent"]
    ] == [
        "delete",
        "update",
        "create"
    ]
    update_changes = stats["operations"]["recent"][1]["details"]["changes"]
    assert {
        "field": "名称",
        "before": "青云宗",
        "after": "青云仙宗"
    } in update_changes


def test_category_field_schema_is_synchronized(
    client: TestClient
) -> None:
    """
    @brief Verify adding a field adds an empty field to sibling cards
    """

    first = create_card(
        client,
        "sect",
        "青云宗",
        "organization/sect.svg"
    )
    second = create_card(
        client,
        "sect",
        "云岚宗",
        "organization/sect.svg"
    )
    update_response = client.patch(
        f"/api/cards/{first['id']}",
        json={
            "custom_fields": [
                {
                    "key": "山门",
                    "value": "东域"
                }
            ]
        }
    )
    assert update_response.status_code == 200

    second_response = client.get(
        f"/api/cards/{second['id']}"
    )
    assert second_response.json()["custom_fields"] == [
        {
            "key": "山门",
            "value": ""
        }
    ]

    schema_response = client.get(
        "/api/card-types/sect/schema"
    )
    assert schema_response.status_code == 200
    assert schema_response.json()["custom_fields"] == [
        {
            "key": "山门",
            "position": 0
        }
    ]

    third = create_card(
        client,
        "sect",
        "玄月宗",
        "organization/sect.svg"
    )
    assert third["custom_fields"] == [
        {
            "key": "山门",
            "value": ""
        }
    ]

    stats_response = client.get(
        "/api/stats",
        params={"operation_limit": 10}
    )
    latest_update = next(
        operation
        for operation in stats_response.json()["operations"]["recent"]
        if operation["action"] == "update"
    )
    assert {
        "field": "自定义字段「山门」",
        "before": None,
        "after": "东域"
    } in latest_update["details"]["changes"]

    clear_response = client.patch(
        f"/api/cards/{first['id']}",
        json={
            "custom_fields": [
                {
                    "key": "山门",
                    "value": ""
                }
            ]
        }
    )
    assert clear_response.status_code == 200
    assert clear_response.json()["custom_fields"] == [
        {
            "key": "山门",
            "value": ""
        }
    ]
    assert client.get(
        "/api/card-types/sect/schema"
    ).json()["custom_fields"] == [
        {
            "key": "山门",
            "position": 0
        }
    ]

    delete_response = client.patch(
        f"/api/cards/{first['id']}",
        json={
            "custom_fields": [],
            "removed_field_keys": [
                "山门"
            ]
        }
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["custom_fields"] == []
    assert client.get(
        "/api/card-types/sect/schema"
    ).json()["custom_fields"] == []
    for card_id in [
        second["id"],
        third["id"]
    ]:
        assert client.get(
            f"/api/cards/{card_id}"
        ).json()["custom_fields"] == []


def test_custom_relation_schema_is_shared_by_category(
    client: TestClient
) -> None:
    """
    @brief Verify custom relationship labels become category schema slots
    """

    item = create_card(
        client,
        "item",
        "青锋剑",
        "item/weapon.svg"
    )
    first = create_card(
        client,
        "character",
        "林昭",
        "character/player.svg"
    )
    create_card(
        client,
        "character",
        "顾青",
        "character/player.svg"
    )
    update_response = client.patch(
        f"/api/cards/{first['id']}",
        json={
            "relations": [
                {
                    "target_card_id": item["id"],
                    "target_type": "item",
                    "label": "本命法器",
                    "inverse_label": "祭炼者"
                }
            ]
        }
    )
    assert update_response.status_code == 200

    schema_response = client.get(
        "/api/card-types/character/schema"
    )
    assert schema_response.status_code == 200
    assert schema_response.json()["custom_relations"] == [
        {
            "forward_label": "本命法器",
            "inverse_label": "祭炼者",
            "position": 0
        }
    ]

    stats_response = client.get(
        "/api/stats",
        params={"operation_limit": 10}
    )
    relation_change = stats_response.json()["operations"]["recent"][0]["details"]["changes"][0]
    assert relation_change == {
        "field": "关联「本命法器」",
        "before": "未关联",
        "after": "青锋剑"
    }

    clear_response = client.patch(
        f"/api/cards/{first['id']}",
        json={"relations": []}
    )
    assert clear_response.status_code == 200
    assert clear_response.json()["relations"] == []
    assert client.get(
        "/api/card-types/character/schema"
    ).json()["custom_relations"] == [
        {
            "forward_label": "本命法器",
            "inverse_label": "祭炼者",
            "position": 0
        }
    ]

    delete_response = client.patch(
        f"/api/cards/{first['id']}",
        json={
            "relations": [],
            "removed_custom_relations": [
                {
                    "forward_label": "本命法器",
                    "inverse_label": "祭炼者"
                }
            ]
        }
    )
    assert delete_response.status_code == 200
    assert client.get(
        "/api/card-types/character/schema"
    ).json()["custom_relations"] == []
