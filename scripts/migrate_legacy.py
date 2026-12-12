"""旧 bot 库 → 新库迁移。

源、目标都必须是 PostgreSQL；脚本在一个事务里复制、核对计数后提交，任何一张
表计数不一致都会回滚。``--dry-run`` 执行同样流程但最后回滚，用于 staging 演练。

用法：
    uv run python scripts/migrate_legacy.py \
        --source postgresql://user:pass@host/olddb \
        --target postgresql://user:pass@host/newdb \
        --fernet-key "$OLD_FERNET_KEY" \
        --new-fernet-key "$FERNET_KEY" \
        --hash-salt "$OLD_HASH_SALT" \
        --client-id "$LEMONKUMA_CLIENT_ID" \
        --dry-run

正式运行前目标表必须为空；``--reset`` 会先 TRUNCATE（仅 staging）。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import sys
from collections import Counter
from dataclasses import dataclass, field

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

TABLES = [
    "users",
    "identities",
    "bootstrap_tokens",
    "pending_bindings",
    "pending_notices",
    "user_configs",
    "user_bindings",
    "groups",
    "group_identities",
    "gallery_messages",
    "gallery_poll",
    "arcades",
    "arcade_aliases",
    "arcade_last_actions",
    "arcade_bindings",
    "wordle_games",
    "wordle_opened_chars",
    "wordle_game_contents",
    "wordle_tips",
    "wordle_parts",
    "wordle_scores",
    "wordle_times",
    "star_balances",
    "star_actions",
    "star_daily_bonuses",
    "ranking_records",
    "behavior_logs",
    "song_aliases",
    "bvid_records",
]

SERIALS = {
    "users": "id",
    "bootstrap_tokens": "id",
    "pending_bindings": "id",
    "pending_notices": "id",
    "gallery_messages": "id",
    "gallery_poll": "id",
    "arcade_aliases": "id",
    "arcade_bindings": "id",
    "wordle_opened_chars": "id",
    "wordle_game_contents": "id",
    "wordle_tips": "id",
    "wordle_parts": "id",
    "wordle_scores": "id",
    "wordle_times": "id",
    "star_actions": "id",
    "ranking_records": "id",
    "behavior_logs": "id",
    "song_aliases": "id",
}


def normalize_dsn(url: str) -> str:
    return (
        url.replace("postgresql+psycopg://", "postgresql+psycopg://")
        .replace("postgresql+asyncpg://", "postgresql+psycopg://")
        .replace("postgresql://", "postgresql+psycopg://")
        .replace("postgres://", "postgresql+psycopg://")
    )


def mask_qq(qq: str) -> str:
    return f"QQ {qq[:2]}****{qq[-2:]}" if len(qq) >= 7 else f"QQ {qq}"


@dataclass
class Migration:
    source: AsyncConnection
    target: AsyncConnection
    fernet_key: str
    hash_salt: str
    new_fernet_key: str = ""
    client_id: str = ""
    stats: Counter = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)
    hash_to_user: dict[str, int] = field(default_factory=dict)
    hash_to_group: dict[str, int] = field(default_factory=dict)
    created_users: int = 0

    def old_hash(self, value: str) -> str:
        digest = hmac.new(
            self.hash_salt.encode(), value.encode(), hashlib.sha256
        ).hexdigest()
        return digest[:8]

    def remap_user_hash(self, value: str) -> str:
        user_id = self.hash_to_user.get(value)
        if user_id is None:
            self.stats["hash.unmatched"] += 1
            return value
        self.stats["hash.remapped"] += 1
        return self.old_hash(f"user:{user_id}")

    # ---------- 源读取 ----------

    async def exists(self, table: str) -> bool:
        return (
            await self.source.scalar(text("select to_regclass(:name)"), {"name": table})
            is not None
        )

    async def rows(self, table: str) -> list[dict]:
        if not await self.exists(table):
            self.stats[f"table.missing:{table}"] += 1
            return []
        result = await self.source.execute(text(f'select * from "{table}"'))
        return [dict(row) for row in result.mappings()]

    async def source_count(self, table: str) -> int:
        if not await self.exists(table):
            return 0
        return int(await self.source.scalar(text(f'select count(*) from "{table}"')))

    async def target_count(self, table: str) -> int:
        return int(await self.target.scalar(text(f'select count(*) from "{table}"')))

    async def insert(self, table: str, rows: list[dict]) -> None:
        if not rows:
            return
        before = await self.target_count(table)
        columns = list(rows[0])
        values = ", ".join(f":{column}" for column in columns)
        statement = text(
            f'insert into "{table}" ({", ".join(columns)}) values ({values}) '
            "on conflict do nothing"
        )
        await self.target.execute(statement, rows)
        after = await self.target_count(table)
        self.stats[f"copied:{table}"] += after - before
        self.stats[f"conflict:{table}"] += len(rows) - (after - before)

    # ---------- 各域 ----------

    async def migrate(self) -> None:
        await self.build_hash_maps()

        users = [
            {"id": r["id"], "is_admin": r["is_admin"]} for r in await self.rows("users")
        ]
        await self.insert("users", users)
        user_ids = {r["id"] for r in users}

        identities: list[dict] = []
        for r in await self.rows("identities"):
            if r["user_id"] not in user_ids:
                self.stats["identities.orphan"] += 1
                continue
            identities.append(
                {
                    "platform": self.platform(r["platform"]),
                    "external_id": r["external_id"],
                    "user_id": r["user_id"],
                    "verified": r["verified"],
                }
            )
        await self.insert("identities", identities)

        await self.insert(
            "bootstrap_tokens",
            [dict(r) for r in await self.rows("bootstrap_tokens")],
        )
        await self.insert(
            "pending_bindings",
            [
                {
                    "id": r["id"],
                    "requester_platform": self.platform(r["requester_platform"]),
                    "requester_external_id": r["requester_external_id"],
                    "code": r["code"],
                    "created_at": r["created_at"],
                }
                for r in await self.rows("pending_bindings")
            ],
        )
        await self.insert(
            "pending_notices",
            [
                {
                    "id": r["id"],
                    "platform": self.platform(r["platform"]),
                    "external_id": r["external_id"],
                    "text": r["text"],
                    "created_at": r["created_at"],
                }
                for r in await self.rows("pending_notices")
            ],
        )

        await self.migrate_openid_bindings(user_ids)
        await self.migrate_configs(user_ids)

        all_group_rows = await self.rows("groups")
        group_identities = await self.rows("group_identities")
        qq_group_ids = {
            r["group_id"]
            for r in group_identities
            if self.platform(r["platform"]) == "qqapi"
        }
        groups = [{"id": r["id"]} for r in all_group_rows if r["id"] in qq_group_ids]
        self.stats["groups.onebot_only"] += len(all_group_rows) - len(groups)
        await self.insert("groups", groups)
        group_ids = {r["id"] for r in groups}
        await self.insert(
            "group_identities",
            [
                {
                    "platform": self.platform(r["platform"]),
                    "external_id": r["external_id"],
                    "group_id": r["group_id"],
                }
                for r in group_identities
                if r["group_id"] in group_ids
            ],
        )

        await self.insert(
            "gallery_messages",
            [
                dict(r)
                for r in await self.rows("gallery_messages")
                if r["group_id"] in group_ids
            ],
        )
        polls: list[dict] = []
        seen_polls: set[tuple[str, str]] = set()
        for r in sorted(
            await self.rows("gallery_poll"), key=lambda r: (r["created_at"], r["id"])
        ):
            row = {**dict(r), "user_hash": self.remap_user_hash(r["user_hash"])}
            key = (row["item_id"], row["user_hash"])
            if key in seen_polls:
                self.stats["deduped:gallery_poll"] += 1
                continue
            seen_polls.add(key)
            polls.append(row)
        await self.insert("gallery_poll", polls)

        await self.migrate_queue(user_ids, group_ids)
        await self.migrate_wordle(group_ids, user_ids)
        await self.migrate_misc(user_ids)

    def platform(self, value: str) -> str:
        low = value.lower()
        return "qq_client" if ("client" in low or "onebot" in low) else "qqapi"

    def subject_ref(self, user_id: int) -> str | None:
        if not self.client_id:
            return None
        digest = hashlib.sha256(f"{self.client_id}:{user_id}".encode()).hexdigest()
        return f"ref:{digest}"

    async def build_hash_maps(self) -> None:
        for r in await self.rows("users"):
            self.hash_to_user.setdefault(self.old_hash(f"user:{r['id']}"), r["id"])
        for r in await self.rows("identities"):
            for key in (
                r["external_id"],
                f"{r['platform']}:{r['external_id']}",
                f"{r['platform'].lower()}:{r['external_id']}",
            ):
                self.hash_to_user.setdefault(self.old_hash(key), r["user_id"])
        for r in await self.rows("user_configs"):
            if r["legacy_qq_id"]:
                for key in (
                    r["legacy_qq_id"],
                    f"QQClient:{r['legacy_qq_id']}",
                    f"qq_client:{r['legacy_qq_id']}",
                ):
                    self.hash_to_user.setdefault(self.old_hash(key), r["user_id"])
        for r in await self.rows("group_identities"):
            for key in (
                r["external_id"],
                f"{r['platform']}:{r['external_id']}",
                f"{r['platform'].lower()}:{r['external_id']}",
            ):
                self.hash_to_group.setdefault(self.old_hash(key), r["group_id"])

    async def migrate_openid_bindings(self, user_ids: set[int]) -> None:
        """旧表只有 openid→QQ号；QQ号经 identities 解析为内部用户，找不到就建。"""
        qq_to_user = {
            r["external_id"]: r["user_id"]
            for r in await self.rows("identities")
            if self.platform(r["platform"]) == "qq_client"
        }
        rows: list[dict] = []
        for r in await self.rows("openid_binding"):
            user_id = qq_to_user.get(r["user_id"])
            if user_id is None:
                self.created_users += 1
                user_id = int(
                    await self.target.scalar(
                        text("insert into users (is_admin) values (false) returning id")
                    )
                )
                user_ids.add(user_id)
                qq_to_user[r["user_id"]] = user_id
                await self.insert(
                    "identities",
                    [
                        {
                            "platform": "qq_client",
                            "external_id": r["user_id"],
                            "user_id": user_id,
                            "verified": False,
                        }
                    ],
                )
            self.hash_to_user.setdefault(self.old_hash(r["user_openid"]), user_id)
            rows.append(
                {
                    "platform": "qqapi",
                    "external_id": r["user_openid"],
                    "user_id": user_id,
                    "verified": True,
                }
            )
        await self.insert("identities", rows)
        self.stats["openid_binding.resolved"] += len(rows)

    async def migrate_configs(self, user_ids: set[int]) -> None:
        fernet = Fernet(self.fernet_key.encode()) if self.fernet_key else None
        new_fernet = (
            Fernet(self.new_fernet_key.encode()) if self.new_fernet_key else None
        )
        raw_configs = await self.rows("user_configs")
        has_tokens = any(r["lx_personal_token"] for r in raw_configs)
        bindings: list[dict] = []
        configs: list[dict] = []
        for r in raw_configs:
            if r["user_id"] not in user_ids:
                self.stats["user_configs.orphan"] += 1
                continue
            token = r["lx_personal_token"]
            if token and fernet is not None:
                try:
                    token = fernet.decrypt(token.encode()).decode()
                except InvalidToken:
                    self.stats["token.decrypt_failed"] += 1
                    token = None
            if token and new_fernet is not None:
                token = new_fernet.encrypt(token.encode()).decode()
            configs.append({**dict(r), "lx_personal_token": token})
        if has_tokens and fernet is None:
            self.errors.append("源库有加密令牌，但未提供 --fernet-key")
        if has_tokens and new_fernet is None:
            self.errors.append("源库有加密令牌，但未提供 --new-fernet-key")
        configs_by_user = {c["user_id"]: c for c in configs}
        for user in user_ids:
            qq = (configs_by_user.get(user) or {}).get("legacy_qq_id")
            bindings.append(
                {
                    "user_id": user,
                    "subject_ref": self.subject_ref(user),
                    "status": "unbound",
                    "binding_label": mask_qq(qq) if qq else None,
                }
            )
        await self.insert("user_configs", configs)
        await self.insert("user_bindings", bindings)

    async def migrate_queue(self, user_ids: set[int], group_ids: set[int]) -> None:
        await self.insert("arcades", [dict(r) for r in await self.rows("arcades")])
        await self.insert(
            "arcade_aliases", [dict(r) for r in await self.rows("arcade_aliases")]
        )

        external_to_user = {
            r["external_id"]: r["user_id"] for r in await self.rows("identities")
        }
        external_to_group = {
            r["external_id"]: r["group_id"] for r in await self.rows("group_identities")
        }
        actions: list[dict] = []
        for r in await self.rows("arcade_last_actions"):
            group_id = external_to_group.get(r["group_id"]) if r["group_id"] else None
            operator_id = (
                external_to_user.get(r["operator_id"]) if r["operator_id"] else None
            )
            if group_id not in group_ids or operator_id not in user_ids:
                self.stats["arcade_last_actions.skipped"] += 1
                continue
            actions.append(
                {
                    "arcade_id": r["arcade_id"],
                    "group_id": group_id,
                    "operator_id": operator_id,
                    "action_time": r["action_time"],
                    "before_count": r["before_count"],
                }
            )
        await self.insert("arcade_last_actions", actions)

        bindings: list[dict] = []
        for r in await self.rows("arcade_bindings"):
            group_id = self.hash_to_group.get(r["group_hash"])
            if group_id is None:
                self.stats["arcade_bindings.unmatched"] += 1
                continue
            bindings.append({"arcade_id": r["arcade_id"], "group_id": group_id})
        await self.insert("arcade_bindings", bindings)

    async def migrate_wordle(self, group_ids: set[int], user_ids: set[int]) -> None:
        games = [
            dict(r)
            for r in await self.rows("wordle_games")
            if r["group_id"] in group_ids
        ]
        await self.insert("wordle_games", games)
        await self.insert(
            "wordle_opened_chars",
            [
                dict(r)
                for r in await self.rows("wordle_opened_chars")
                if r["group_id"] in group_ids and r["owner_id"] in user_ids
            ],
        )
        contents = [
            {
                **dict(r),
                "pic_count": r["pic_times"],
                "aud_count": r["aud_times"],
                "opc_count": r["opc_times"],
            }
            for r in await self.rows("wordle_game_contents")
            if r["group_id"] in group_ids
        ]
        for row in contents:
            row.pop("pic_times", None)
            row.pop("aud_times", None)
            row.pop("opc_times", None)
        await self.insert("wordle_game_contents", contents)
        content_ids = {r["id"] for r in contents}
        await self.insert(
            "wordle_tips",
            [
                dict(r)
                for r in await self.rows("wordle_tips")
                if r["game_content_id"] in content_ids
            ],
        )
        await self.insert(
            "wordle_parts",
            [
                dict(r)
                for r in await self.rows("wordle_parts")
                if r["game_content_id"] in content_ids and r["owner_id"] in user_ids
            ],
        )

    async def migrate_misc(self, user_ids: set[int]) -> None:
        for table in (
            "wordle_scores",
            "wordle_times",
            "star_balances",
            "star_daily_bonuses",
            "ranking_records",
        ):
            await self.insert(
                table,
                [dict(r) for r in await self.rows(table) if r["owner_id"] in user_ids],
            )
        await self.insert(
            "star_actions",
            [
                {
                    "id": r["id"],
                    "owner_id": r["owner_id"],
                    "before": r["before_balance"],
                    "after": r["after_balance"],
                    "cause": r["cause"],
                    "created_at": r["created_at"],
                }
                for r in await self.rows("star_actions")
                if r["owner_id"] in user_ids
            ],
        )
        await self.insert(
            "behavior_logs",
            [
                {**dict(r), "user_hash": self.remap_user_hash(r["user_hash"])}
                for r in await self.rows("behavior_logs")
            ],
        )
        await self.insert(
            "song_aliases", [dict(r) for r in await self.rows("song_aliases")]
        )
        await self.insert(
            "bvid_records", [dict(r) for r in await self.rows("bvid_records")]
        )

    # ---------- 核对与收尾 ----------

    async def verify(self) -> None:
        for table in TABLES:
            source_rows = await self.source_count(table)
            expected = self.stats.get(f"copied:{table}", 0)
            if table == "users":
                expected += self.created_users
            actual = await self.target_count(table)
            self.stats[f"source:{table}"] = source_rows
            self.stats[f"verify:{table}"] = actual
            if expected != actual:
                self.errors.append(f"{table}: 应写入 {expected} 行，目标 {actual} 行")
            conflict = self.stats.get(f"conflict:{table}", 0)
            if conflict:
                self.errors.append(f"{table}: {conflict} 行主键冲突未写入")
        if await self.target_count("users") == 0:
            self.errors.append("users 为空")

    async def reset_sequences(self) -> None:
        for table, column in SERIALS.items():
            sequence = await self.target.scalar(
                text("select pg_get_serial_sequence(:table, :column)"),
                {"table": table, "column": column},
            )
            if sequence:
                await self.target.execute(
                    text(
                        f"select setval('{sequence}', "
                        f'coalesce((select max({column}) from "{table}"), 1), true)'
                    )
                )


async def run(args: argparse.Namespace) -> int:
    source_engine = create_async_engine(normalize_dsn(args.source))
    target_engine = create_async_engine(normalize_dsn(args.target))
    try:
        async with source_engine.connect() as source, target_engine.connect() as target:
            await source.execute(
                text("set transaction isolation level repeatable read")
            )
            migration = Migration(
                source,
                target,
                args.fernet_key,
                args.hash_salt,
                new_fernet_key=args.new_fernet_key,
                client_id=args.client_id,
            )
            transaction = await target.begin()
            try:
                existing = [
                    table for table in TABLES if await migration.target_count(table)
                ]
                if existing and not args.reset:
                    print(
                        f"目标表非空：{', '.join(existing)}；先 --reset 或清库",
                        file=sys.stderr,
                    )
                    return 2
                if existing:
                    await target.execute(
                        text(
                            "truncate "
                            + ", ".join(f'"{table}"' for table in reversed(TABLES))
                            + " cascade"
                        )
                    )

                await migration.migrate()
                await migration.verify()
                await migration.reset_sequences()

                for key in sorted(migration.stats):
                    print(f"{key}: {migration.stats[key]}")
                print(f"created_users: {migration.created_users}")
                for error in migration.errors:
                    print(f"ERROR: {error}", file=sys.stderr)

                if args.dry_run:
                    await transaction.rollback()
                    print("dry-run：已回滚")
                elif migration.errors:
                    await transaction.rollback()
                    print("核对失败：已回滚", file=sys.stderr)
                else:
                    await transaction.commit()
                    print("迁移完成")
                return 1 if migration.errors else 0
            finally:
                if transaction.is_active:
                    await transaction.rollback()
    finally:
        await source_engine.dispose()
        await target_engine.dispose()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--fernet-key", default="")
    parser.add_argument("--new-fernet-key", default="")
    parser.add_argument("--hash-salt", default="")
    parser.add_argument("--client-id", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--reset", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    raise SystemExit(asyncio.run(run(parse_args()), loop_factory=loop_factory))
