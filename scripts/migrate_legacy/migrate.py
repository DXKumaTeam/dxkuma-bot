from __future__ import annotations

import argparse
import asyncio
import os
from collections import Counter

from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

OLD_PLATFORM_QQ = "qq_api"
NEW_PLATFORM = "qqapi"


def _hash(salt: str, value: str) -> str:
    import hashlib
    import hmac

    return hmac.new(salt.encode(), value.encode(), hashlib.sha256).hexdigest()[:8]


async def fetch(engine, sql: str, **params) -> list[dict]:
    async with engine.connect() as conn:
        result = await conn.execute(text(sql), params)
        return [dict(row._mapping) for row in result]


async def execute(engine, sql: str, rows: list[dict]) -> None:
    if not rows:
        return
    async with engine.begin() as conn:
        await conn.execute(text(sql), rows)


SEQ_TABLES = (
    "users",
    "groups",
    "arcade_aliases",
    "arcade_bindings",
    "gallery_messages",
    "ranking_records",
    "song_aliases",
    "behavior_logs",
    "gallery_poll",
    "star_actions",
    "wordle_game_contents",
    "wordle_opened_chars",
    "wordle_tips",
    "wordle_parts",
    "wordle_scores",
    "wordle_times",
)


async def reset_sequences(engine) -> None:
    """显式写入主键后把序列推到 max(id)，避免上线后新插入撞号。"""
    if engine.dialect.name != "postgresql":
        return
    async with engine.begin() as conn:
        for table in SEQ_TABLES:
            await conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
                    f" COALESCE((SELECT MAX(id) FROM {table}), 1))"
                )
            )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-nonempty", action="store_true")
    args = parser.parse_args()

    old_url = os.environ["LEGACY_DB_URL"]
    new_url = os.environ["TARGET_DB_URL"]
    salt = os.environ["HASH_SALT"]
    cipher_old = Fernet(os.environ["OLD_FERNET_KEY"].encode())
    cipher_new = Fernet(os.environ["FERNET_KEY"].encode())

    old = create_async_engine(old_url)
    new = create_async_engine(new_url)
    stats: Counter[str] = Counter()

    if not args.dry_run and not args.allow_nonempty:
        existing = await fetch(new, "SELECT id FROM users LIMIT 1")
        if existing:
            raise SystemExit("目标 users 非空，使用 --allow-nonempty 覆盖上下文")

    # ---- 用户域 ----
    users = await fetch(old, "SELECT id, is_admin FROM users ORDER BY id")
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO users (id, is_admin) VALUES (:id, :is_admin)"
            " ON CONFLICT (id) DO NOTHING",
            users,
        )
    stats["users"] += len(users)

    identities = [
        r
        for r in await fetch(
            old, "SELECT platform, external_id, user_id, verified FROM identities"
        )
        if r["platform"] == OLD_PLATFORM_QQ
    ]
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO identities (platform, external_id, user_id, verified)"
            " VALUES (:platform, :external_id, :user_id, :verified)"
            " ON CONFLICT (platform, external_id) DO NOTHING",
            [{**r, "platform": NEW_PLATFORM} for r in identities],
        )
    stats["identities"] += len(identities)

    # openid_binding：user_openid 并入 identities（优先接现有 qq 号身份）
    bindings_legacy = await fetch(
        old, "SELECT user_openid, user_id FROM openid_binding"
    )
    qq_map = {
        r["external_id"]: r["user_id"]
        for r in await fetch(
            old,
            "SELECT external_id, user_id FROM identities WHERE platform = :p",
            p="qq_client",
        )
    }
    merged = []
    for row in bindings_legacy:
        user_id = qq_map.get(row["user_id"])
        if user_id is None:
            stats["openid_binding.skipped"] += 1
            continue
        merged.append(
            {
                "platform": NEW_PLATFORM,
                "external_id": row["user_openid"],
                "user_id": user_id,
                "verified": True,
            }
        )
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO identities (platform, external_id, user_id, verified)"
            " VALUES (:platform, :external_id, :user_id, :verified)"
            " ON CONFLICT (platform, external_id) DO NOTHING",
            merged,
        )
    stats["openid_binding"] += len(merged)

    configs = await fetch(
        old,
        "SELECT user_id, legacy_qq_id, frame, plate, icon, rating_tj, source,"
        " lx_personal_token, allow_other FROM user_configs",
    )
    for row in configs:
        token = row["lx_personal_token"]
        row["lx_personal_token"] = (
            cipher_new.encrypt(cipher_old.decrypt(token.encode())).decode()
            if token
            else None
        )
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO user_configs (user_id, legacy_qq_id, frame, plate, icon,"
            " rating_tj, source, lx_personal_token, allow_other) VALUES"
            " (:user_id, :legacy_qq_id, :frame, :plate, :icon, :rating_tj, :source,"
            " :lx_personal_token, :allow_other) ON CONFLICT (user_id) DO NOTHING",
            configs,
        )
    stats["user_configs"] += len(configs)

    # user_bindings：预生成 subject_ref，状态同步旧令牌存在与否
    client_id = os.environ.get("LEMONKUMA_CLIENT_ID", "")
    bind_rows = []
    for row in users:
        config = next((c for c in configs if c["user_id"] == row["id"]), None)
        import hashlib

        ref = "ref:" + hashlib.sha256(f"{client_id}:{row['id']}".encode()).hexdigest()
        bind_rows.append(
            {
                "user_id": row["id"],
                "subject_ref": ref,
                "status": "unbound",
                "binding_label": (
                    f"QQ {config['legacy_qq_id'][:2]}****{config['legacy_qq_id'][-2:]}"
                    if config
                    and config.get("legacy_qq_id")
                    and len(config["legacy_qq_id"]) >= 7
                    else None
                ),
            }
        )
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO user_bindings (user_id, subject_ref, status, binding_label)"
            " VALUES (:user_id, :subject_ref, :status, :binding_label)"
            " ON CONFLICT (user_id) DO NOTHING",
            bind_rows,
        )
    stats["user_bindings"] += len(bind_rows)

    for table, cols in (
        ("bootstrap_tokens", "token, created_at"),
        (
            "pending_bindings",
            "requester_platform, requester_external_id, code, created_at",
        ),
        ("pending_notices", "platform, external_id, text, created_at"),
        ("star_balances", "owner_id, balance, is_infinite"),
        ("star_actions", "owner_id, before, after, cause, created_at"),
        ("star_daily_bonuses", "owner_id, reward_date"),
        (
            "ranking_records",
            "id, owner_id, week_key, sfw_count, nsfw_count, video_count, created_at",
        ),
        ("song_aliases", "id, song_id, alias"),
        ("bvid_records", "bvid"),
        (
            "behavior_logs",
            "id, user_hash, command_type, subcommand, full_message, log_time",
        ),
        ("gallery_poll", "id, item_id, user_hash, created_at"),
    ):
        rows = await fetch(old, f"SELECT {cols} FROM {table}")
        if not args.dry_run:
            placeholders = ", ".join(f":{c.strip()}" for c in cols.split(","))
            await execute(
                new,
                f"INSERT INTO {table} ({cols}) VALUES ({placeholders})"
                " ON CONFLICT DO NOTHING",
                rows,
            )
        stats[table] += len(rows)

    # ---- 群域：仅保留有 QQ 群身份的群 ----
    group_ids = await fetch(
        old,
        "SELECT group_id FROM group_identities WHERE platform = :p",
        p=OLD_PLATFORM_QQ,
    )
    keep = sorted({r["group_id"] for r in group_ids})
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO groups (id) VALUES (:id) ON CONFLICT (id) DO NOTHING",
            [{"id": g} for g in keep],
        )
    stats["groups"] += len(keep)

    gident = await fetch(
        old,
        "SELECT external_id, group_id FROM group_identities WHERE platform = :p",
        p=OLD_PLATFORM_QQ,
    )
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO group_identities (platform, external_id, group_id)"
            " VALUES (:platform, :external_id, :group_id)"
            " ON CONFLICT (platform, external_id) DO NOTHING",
            [{**r, "platform": NEW_PLATFORM} for r in gident],
        )
    stats["group_identities"] += len(gident)

    # 群哈希 → 新群 id（旧 bot 用任意平台群标识算 hash）
    all_gident = await fetch(
        old, "SELECT platform, external_id, group_id FROM group_identities"
    )
    hash_to_group: dict[str, int] = {}
    group_by_raw: dict[str, int] = {}
    for row in all_gident:
        if row["group_id"] in keep:
            hash_to_group[_hash(salt, row["external_id"])] = row["group_id"]
            group_by_raw[row["external_id"]] = row["group_id"]
    for row in gident:
        hash_to_group[_hash(salt, row["external_id"])] = row["group_id"]

    gallery_messages = [
        r
        for r in await fetch(
            old, "SELECT id, group_id, message_id, item_id FROM gallery_messages"
        )
        if r["group_id"] in keep
    ]
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO gallery_messages (id, group_id, message_id, item_id)"
            " VALUES (:id, :group_id, :message_id, :item_id)"
            " ON CONFLICT DO NOTHING",
            gallery_messages,
        )
    stats["gallery_messages"] += len(gallery_messages)

    for table, cols in (
        ("arcades", "arcade_id, name, count, action_times"),
        ("arcade_aliases", "id, arcade_id, alias"),
    ):
        rows = await fetch(old, f"SELECT {cols} FROM {table}")
        if not args.dry_run:
            placeholders = ", ".join(f":{c.strip()}" for c in cols.split(","))
            await execute(
                new,
                f"INSERT INTO {table} ({cols}) VALUES ({placeholders})"
                " ON CONFLICT DO NOTHING",
                rows,
            )
        stats[table] += len(rows)

    arcade_bindings = await fetch(
        old, "SELECT id, arcade_id, group_hash FROM arcade_bindings"
    )
    mapped_bindings = []
    for row in arcade_bindings:
        group_id = hash_to_group.get(row["group_hash"])
        if group_id is None:
            stats["arcade_bindings.skipped"] += 1
            continue
        mapped_bindings.append({**row, "group_id": group_id})
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO arcade_bindings (id, arcade_id, group_id)"
            " VALUES (:id, :arcade_id, :group_id) ON CONFLICT DO NOTHING",
            mapped_bindings,
        )
    stats["arcade_bindings"] += len(mapped_bindings)

    last_actions = await fetch(
        old,
        "SELECT arcade_id, group_id, operator_id, action_time, before_count"
        " FROM arcade_last_actions",
    )
    mapped_last = []
    for row in last_actions:
        group_id = group_by_raw.get(str(row["group_id"]))
        if group_id is None:
            stats["arcade_last_actions.skipped"] += 1
            continue
        mapped_last.append({**row, "group_id": group_id})
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO arcade_last_actions (arcade_id, group_id, operator_id,"
            " action_time, before_count) VALUES (:arcade_id, :group_id,"
            " :operator_id, :action_time, :before_count) ON CONFLICT DO NOTHING",
            mapped_last,
        )
    stats["arcade_last_actions"] += len(mapped_last)

    # ---- wordle：仅保留群 ----
    games = [
        r
        for r in await fetch(old, "SELECT group_id, updated_at FROM wordle_games")
        if r["group_id"] in keep
    ]
    if not args.dry_run:
        await execute(
            new,
            "INSERT INTO wordle_games (group_id, updated_at)"
            " VALUES (:group_id, :updated_at) ON CONFLICT DO NOTHING",
            games,
        )
    stats["wordle_games"] += len(games)

    contents = [
        r
        for r in await fetch(
            old,
            'SELECT id, group_id, "index", title, song_id, is_correct, pic_count,'
            " aud_count, opc_count FROM wordle_game_contents",
        )
        if r["group_id"] in keep
    ]
    if not args.dry_run:
        await execute(
            new,
            'INSERT INTO wordle_game_contents (id, group_id, "index", title, song_id,'
            " is_correct, pic_count, aud_count, opc_count) VALUES (:id, :group_id,"
            " :index, :title, :song_id, :is_correct, :pic_count, :aud_count,"
            " :opc_count) ON CONFLICT DO NOTHING",
            contents,
        )
    stats["wordle_game_contents"] += len(contents)
    content_ids = {r["id"] for r in contents}

    for table, cols, fk in (
        ("wordle_opened_chars", "id, group_id, char, owner_id", None),
        ("wordle_tips", "id, game_content_id, tip", "game_content_id"),
        ("wordle_parts", "id, game_content_id, owner_id", "game_content_id"),
        (
            "wordle_scores",
            "id, owner_id, oc_times, it_times, pt_times, ad_times, is_guesser, score",
            None,
        ),
        ("wordle_times", "id, owner_id, created_at", None),
    ):
        rows = await fetch(old, f"SELECT {cols} FROM {table}")
        if fk:
            rows = [r for r in rows if r[fk] in content_ids]
        elif "group_id" in cols:
            rows = [r for r in rows if r["group_id"] in keep]
        if not args.dry_run:
            placeholders = ", ".join(f":{c.strip()}" for c in cols.split(","))
            await execute(
                new,
                f"INSERT INTO {table} ({cols}) VALUES ({placeholders})"
                " ON CONFLICT DO NOTHING",
                rows,
            )
        stats[table] += len(rows)

    if not args.dry_run:
        await reset_sequences(new)

    print("dry-run" if args.dry_run else "migrated")
    for key, value in sorted(stats.items()):
        print(f"{key}: {value}")
    await old.dispose()
    await new.dispose()


if __name__ == "__main__":
    asyncio.run(main())
