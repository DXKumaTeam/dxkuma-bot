from __future__ import annotations

from datetime import date, datetime

from nonebot_plugin_orm import Model
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column


class User(Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(256), nullable=True)


class Identity(Model):
    __tablename__ = "identities"

    platform: Mapped[str] = mapped_column(String(16), primary_key=True)
    external_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class UserBinding(Model):
    __tablename__ = "user_bindings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    subject_ref: Mapped[str | None] = mapped_column(String(96), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="unbound", nullable=False)
    binding_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class BootstrapToken(Model):
    __tablename__ = "bootstrap_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PendingBinding(Model):
    __tablename__ = "pending_bindings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requester_platform: Mapped[str] = mapped_column(String(16))
    requester_external_id: Mapped[str] = mapped_column(String(64))
    code: Mapped[str] = mapped_column(String(8), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PendingNotice(Model):
    __tablename__ = "pending_notices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Group(Model):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)


class GroupIdentity(Model):
    __tablename__ = "group_identities"

    platform: Mapped[str] = mapped_column(String(16), primary_key=True)
    external_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True, nullable=False
    )


class UserConfig(Model):
    __tablename__ = "user_configs"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    legacy_qq_id: Mapped[str | None] = mapped_column(String(10), nullable=True)
    frame: Mapped[str] = mapped_column(String(6), default="558001", nullable=False)
    plate: Mapped[str] = mapped_column(String(6), default="458001", nullable=False)
    icon: Mapped[str] = mapped_column(String(6), default="458001", nullable=False)
    rating_tj: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    lx_personal_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    allow_other: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StarBalance(Model):
    __tablename__ = "star_balances"

    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_infinite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class StarAction(Model):
    __tablename__ = "star_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    before: Mapped[int] = mapped_column(Integer)
    after: Mapped[int] = mapped_column(Integer)
    cause: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class StarDailyBonus(Model):
    __tablename__ = "star_daily_bonuses"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    reward_date: Mapped[date] = mapped_column(Date, primary_key=True)


class RankingRecord(Model):
    __tablename__ = "ranking_records"
    __table_args__ = (UniqueConstraint("owner_id", "week_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    week_key: Mapped[str] = mapped_column(String(6), index=True)
    sfw_count: Mapped[int] = mapped_column(Integer, default=0)
    nsfw_count: Mapped[int] = mapped_column(Integer, default=0)
    video_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[date] = mapped_column(Date)


class SongAlias(Model):
    __tablename__ = "song_aliases"
    __table_args__ = (UniqueConstraint("song_id", "alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    song_id: Mapped[int] = mapped_column(Integer, index=True)
    alias: Mapped[str] = mapped_column(Text, index=True)


class BehaviorLog(Model):
    __tablename__ = "behavior_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_hash: Mapped[str] = mapped_column(String(8), index=True)
    command_type: Mapped[str] = mapped_column(Text, index=True)
    subcommand: Mapped[str] = mapped_column(Text, index=True)
    full_message: Mapped[str] = mapped_column(Text)
    log_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class BvidRecord(Model):
    __tablename__ = "bvid_records"

    bvid: Mapped[str] = mapped_column(String(12), primary_key=True)


class GalleryMessage(Model):
    __tablename__ = "gallery_messages"
    __table_args__ = (UniqueConstraint("group_id", "message_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True
    )
    message_id: Mapped[str] = mapped_column(Text, index=True)
    item_id: Mapped[str] = mapped_column(String(8), index=True)


class GalleryPoll(Model):
    __tablename__ = "gallery_poll"
    __table_args__ = (UniqueConstraint("item_id", "user_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    item_id: Mapped[str] = mapped_column(String(8), index=True)
    user_hash: Mapped[str] = mapped_column(String(8), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Arcade(Model):
    __tablename__ = "arcades"

    arcade_id: Mapped[str] = mapped_column(String(21), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    action_times: Mapped[int] = mapped_column(Integer, default=0)


class ArcadeLastAction(Model):
    __tablename__ = "arcade_last_actions"

    arcade_id: Mapped[str] = mapped_column(
        ForeignKey("arcades.arcade_id"), primary_key=True
    )
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    before_count: Mapped[int] = mapped_column(Integer)


class ArcadeAlias(Model):
    __tablename__ = "arcade_aliases"
    __table_args__ = (UniqueConstraint("arcade_id", "alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    arcade_id: Mapped[str] = mapped_column(
        ForeignKey("arcades.arcade_id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(Text, index=True)


class ArcadeBinding(Model):
    __tablename__ = "arcade_bindings"
    __table_args__ = (UniqueConstraint("arcade_id", "group_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    arcade_id: Mapped[str] = mapped_column(
        ForeignKey("arcades.arcade_id", ondelete="CASCADE"), index=True
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), index=True
    )


class WordleGame(Model):
    __tablename__ = "wordle_games"

    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WordleOpenedChar(Model):
    __tablename__ = "wordle_opened_chars"
    __table_args__ = (UniqueConstraint("group_id", "char"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("wordle_games.group_id"))
    char: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class WordleGameContent(Model):
    __tablename__ = "wordle_game_contents"
    __table_args__ = (UniqueConstraint("group_id", "index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("wordle_games.group_id"))
    index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    song_id: Mapped[int] = mapped_column(Integer)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    pic_count: Mapped[int] = mapped_column(Integer, default=0)
    aud_count: Mapped[int] = mapped_column(Integer, default=0)
    opc_count: Mapped[int] = mapped_column(Integer, default=0)


class WordleTip(Model):
    __tablename__ = "wordle_tips"
    __table_args__ = (UniqueConstraint("game_content_id", "tip"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_content_id: Mapped[int] = mapped_column(
        ForeignKey("wordle_game_contents.id", ondelete="CASCADE")
    )
    tip: Mapped[str] = mapped_column(Text)


class WordlePart(Model):
    __tablename__ = "wordle_parts"
    __table_args__ = (UniqueConstraint("game_content_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_content_id: Mapped[int] = mapped_column(
        ForeignKey("wordle_game_contents.id", ondelete="CASCADE")
    )
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class WordleScore(Model):
    __tablename__ = "wordle_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    oc_times: Mapped[int] = mapped_column(Integer, default=0)
    it_times: Mapped[int] = mapped_column(Integer, default=0)
    pt_times: Mapped[int] = mapped_column(Integer, default=0)
    ad_times: Mapped[int] = mapped_column(Integer, default=0)
    is_guesser: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[float] = mapped_column(Float, default=0)


class WordleTime(Model):
    __tablename__ = "wordle_times"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
