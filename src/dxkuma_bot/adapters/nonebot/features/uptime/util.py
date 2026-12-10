"""isMaiDown 数据源，对齐旧仓 plugins/maimai/uptime/util.py。"""

from __future__ import annotations

from typing import Any

from httpx2 import AsyncClient

_BASE_URL = "https://mai.chongxi.us/api"
USER_AGENT = "dxkuma-bot (+https://www.dxkuma.bot)"

STATUS_SERVICE_NAMES = {
    "net": "NET",
    "delivery": "配信",
    "aime": "会员",
    "title": "标题",
    "member": "公众号（NET）",
    "qr": "公众号（二维码）",
    "bl": "计费",
}


async def _get_json(url: str) -> dict[str, Any]:
    async with AsyncClient(
        http2=True, follow_redirects=True, timeout=5.0
    ) as session:
        response = await session.get(url, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


async def get_status() -> dict[str, Any]:
    return await _get_json(f"{_BASE_URL}/bot")


async def get_status_history() -> dict[str, Any]:
    return await _get_json(f"{_BASE_URL}/status")


def get_latency_series(history: dict[str, Any]) -> dict[str, list[tuple[int, float]]]:
    """按官方 SPA 的规则提取各服务最近 24 小时的延迟趋势。"""
    probes = history.get("probe") or {}
    if not isinstance(probes, dict):
        return {}

    series: dict[str, list[tuple[int, float]]] = {}
    for key, probe in probes.items():
        if not isinstance(probe, dict):
            continue

        buckets: dict[int, float] = {}
        points = probe.get("trend")
        if not isinstance(points, list):
            continue

        for point in points:
            if not isinstance(point, dict):
                continue
            minute = point.get("m")
            latency = point.get("lat")
            if (
                isinstance(minute, bool)
                or not isinstance(minute, (int, float))
                or isinstance(latency, bool)
                or not isinstance(latency, (int, float))
                or latency < 0
                or latency >= 5000
            ):
                continue
            bucket = int(minute // 15)
            buckets[bucket] = max(buckets.get(bucket, latency), latency)

        if not buckets:
            continue

        latest = max(buckets)
        values = [
            (bucket, buckets[bucket])
            for bucket in range(latest - 95, latest + 1)
            if bucket in buckets
        ]
        if values:
            series[STATUS_SERVICE_NAMES.get(key, key)] = values

    return series


def _state_icon(state: str | None) -> str:
    return {
        "ok": "🟩",
        "recovering": "🟦",
        "degraded": "🟨",
        "down": "🟥",
        "maintenance": "🟪",
        "nodata": "⬜️",
    }.get(state, "⬛️")


def format_status(status: dict[str, Any]) -> str:
    state = (
        status.get("verdict_text")
        or status.get("status_text")
        or "未知"
    )
    lines = [f"舞萌DX状态：{state}"]

    summary = status.get("summary")
    if summary:
        lines.append(summary)

    services = status.get("services") or []
    if services:
        lines.append("服务状态：")
        for service in services:
            state_text = service.get("state_text") or service.get("state") or "未知"
            latency = service.get("latency")
            latency_text = f"，{latency} ms" if latency is not None else ""
            name = service.get("name") or service.get("key") or "未知服务"
            icon = _state_icon(service.get("state"))
            lines.append(
                f"  {icon}{name}：{state_text}{latency_text}"
            )

    latency = status.get("latency") or {}
    latency_parts = []
    if latency.get("current_ms") is not None:
        latency_parts.append(f"当前延迟 {latency['current_ms']} ms")
    if latency.get("load_text"):
        latency_parts.append(f"负载{latency['load_text']}")
    if latency.get("volatility_text"):
        volatility_text = latency["volatility_text"]
        latency_parts.append(
            volatility_text
            if volatility_text.startswith("波动")
            else f"波动{volatility_text}"
        )
    if latency_parts:
        lines.append("延迟：" + "，".join(latency_parts))

    reports = status.get("reports") or {}
    report_parts = []
    if reports.get("anomaly_count") is not None:
        report_parts.append(f"异常 {reports['anomaly_count']} 条")
    if reports.get("normal_count") is not None:
        report_parts.append(f"正常 {reports['normal_count']} 条")
    if report_parts:
        lines.append("近一小时上报：" + "，".join(report_parts))

    recent_logs = status.get("recent_logs") or []
    if recent_logs:
        lines.append("近期上报：")
        for log in recent_logs:
            time_ago = log.get("time_ago") or "刚刚"
            region = log.get("region") or "未知地区"
            log_type = log.get("type") or "未知"
            lines.append(f"  {time_ago}｜{region}｜{log_type}")

    broadcast = status.get("broadcast") or {}
    if broadcast.get("msg"):
        lines.append(f"公告：{broadcast['msg']}")

    lines.append("数据来源于 isMaiDown by Chongxi")
    return "\r\n".join(lines)
