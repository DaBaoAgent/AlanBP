"""资源质量评分（0–100）。

规则（各项相加后应用惩罚，最后截断到 0–100）：

- 基础分 5：所有被收录的资源都有。
- GitHub Stars（最多 25）：0 或未富化记 0；否则 min(25, 5 * log10(stars + 1)) —— 对数刻度，
  10 星约 5 分、100 星约 10 分、1000 星约 15 分、10 万星约 25 分。
- 多源收录（最多 20）：min(20, 4 * source_count)，被多个独立目录同时收录说明口碑更稳。
- 链接状态（最多 15）：ok 15 / unknown 8（中性兜底）/ reported_broken 4 / dead 0。
- 元数据完整度（最多 20）：license 6、free_tier 5、描述 ≥ 20 字 4、requires_card 有值 2、last_commit 3。
- 活跃度（最多 15）：最近提交 ≤90 天 9 / ≤365 天 5 / ≤730 天 2；最近探活 ≤90 天 6 / ≤365 天 3。
- 惩罚：status=dead −15；status=reported_broken −6（社区失效报告降权）；broken_reports 每条再 −2（最多 −8）。

榜单主推排除影视追剧与 gpt4free 类逆向 API 等不合规内容，由 BLOCKED_RANKING_KEYWORDS 判定。
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone

BLOCKED_RANKING_KEYWORDS = (
    "gpt4free", "g4f", "追剧", "短剧", "免费看电影", "在线看片", "影视", "破解影视",
    "看片神器", "movie streaming", "free movies",
)


def _get(row, key, default=None):
    try:
        value = row[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def _parse_ts(value):
    """将 ISO 时间字符串或 unix 时间戳转为 epoch 秒；无法解析返回 None。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _days_since(value, now: float):
    ts = _parse_ts(value)
    if ts is None:
        return None
    return max(0.0, (now - ts) / 86400.0)


def score_breakdown(row, now: float | None = None) -> dict:
    """返回各分项得分与最终分数，便于统计与调试。"""
    now = time.time() if now is None else float(now)
    status = (_get(row, "status", "unknown") or "unknown").strip()
    stars = _get(row, "github_stars")
    source_count = max(0, int(_get(row, "source_count", 0) or 0))
    license_name = (_get(row, "license", "") or "").strip()
    free_tier = (_get(row, "free_tier", "") or "").strip()
    description = (_get(row, "description", "") or "").strip()
    requires_card = _get(row, "requires_card")
    last_commit = _get(row, "last_commit", "") or ""
    checked_at = _get(row, "checked_at")
    broken_reports = max(0, int(_get(row, "broken_reports", 0) or 0))

    base = 5.0
    stars_score = 0.0 if not stars or stars <= 0 else min(25.0, 5.0 * math.log10(float(stars) + 1.0))
    sources_score = min(20.0, 4.0 * source_count)
    status_score = {"ok": 15.0, "unknown": 8.0, "reported_broken": 4.0, "dead": 0.0}.get(status, 8.0)

    metadata_score = 0.0
    if license_name:
        metadata_score += 6.0
    if free_tier:
        metadata_score += 5.0
    if len(description) >= 20:
        metadata_score += 4.0
    if requires_card is not None:
        metadata_score += 2.0
    if str(last_commit).strip():
        metadata_score += 3.0
    metadata_score = min(20.0, metadata_score)

    activity_score = 0.0
    commit_days = _days_since(last_commit, now)
    if commit_days is not None:
        if commit_days <= 90:
            activity_score += 9.0
        elif commit_days <= 365:
            activity_score += 5.0
        elif commit_days <= 730:
            activity_score += 2.0
    check_days = _days_since(checked_at, now)
    if check_days is not None:
        if check_days <= 90:
            activity_score += 6.0
        elif check_days <= 365:
            activity_score += 3.0
    activity_score = min(15.0, activity_score)

    penalty = 0.0
    if status == "dead":
        penalty -= 15.0
    elif status == "reported_broken":
        penalty -= 6.0
    if broken_reports:
        penalty -= min(8.0, 2.0 * broken_reports)

    raw = base + stars_score + sources_score + status_score + metadata_score + activity_score + penalty
    total = max(0, min(100, int(round(raw))))
    return {
        "score": total, "base": base, "stars": round(stars_score, 1), "sources": round(sources_score, 1),
        "status": status_score, "metadata": metadata_score, "activity": activity_score,
        "penalty": penalty,
    }


def score_resource(row, now: float | None = None) -> int:
    return score_breakdown(row, now)["score"]


def is_blocked_for_ranking(title: str, description: str = "", category: str = "") -> bool:
    """不合规内容（影视追剧、gpt4free 类逆向 API）不进榜单主推。"""
    haystack = f"{title or ''} {description or ''} {category or ''}".lower()
    return any(keyword in haystack for keyword in BLOCKED_RANKING_KEYWORDS)
