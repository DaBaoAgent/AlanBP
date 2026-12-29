"""众包反馈：解析 GitHub Issue Forms 文本，供 CLI（resource-radar feedback）与测试使用。

支持两种表单（标签见 .github/ISSUE_TEMPLATE/）：

- submit-resource.yml：提交资源（资源名称 / 资源链接 / 分类 / 一句话描述 / 免费额度说明 / 来源）
- report-broken.yml：失效反馈（资源链接 / 发生了什么）

GitHub Issue Forms 渲染出的正文是多个 `### 字段名\n\n值` 片段；未填写的字段会是 `_No response_`。
解析器同时接受 GitHub API 返回的 issue JSON、只含 title/body 的简化 JSON，或纯 Markdown 正文。
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

NO_RESPONSE = "_no response_"
INGEST_LABEL = "ingested"
MAX_URL_LENGTH = 2048
MAX_TITLE_LENGTH = 200
MAX_TEXT_LENGTH = 1000
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

HEADING_ALIASES = {
    "资源名称": "title", "名称": "title", "resource name": "title", "name": "title",
    "资源链接": "url", "链接": "url", "resource url": "url", "url": "url", "网址": "url",
    "分类": "category", "category": "category",
    "一句话描述": "description", "描述": "description", "description": "description", "简介": "description",
    "免费额度说明": "free_tier", "免费额度": "free_tier", "free tier": "free_tier",
    "来源 / 出处（可选）": "origin", "来源/出处（可选）": "origin", "来源": "origin", "source": "origin",
    "发生了什么": "symptom", "失效现象": "symptom", "现象": "symptom", "what happened": "symptom",
}

HEADING_RE = re.compile(r"^\s{0,3}#{2,4}\s+(.+?)\s*$")
SUBMIT_TITLE_RE = re.compile(r"^\s*[\[【]\s*(提交资源|submit|submission)", re.IGNORECASE)
BROKEN_TITLE_RE = re.compile(r"^\s*[\[【]\s*(失效反馈|失效|broken|report)", re.IGNORECASE)
SUBMIT_LABELS = {"submission", "submit", "提交资源", "resource"}
BROKEN_LABELS = {"broken", "report-broken", "失效反馈", "失效报告"}


def _clean_value(value: str) -> str:
    text = (value or "").strip()
    if text.lower() == NO_RESPONSE:
        return ""
    text = text.strip("`").strip()
    return "" if text.lower() == NO_RESPONSE else text


def parse_issue_body(body: str) -> dict:
    """把 Issue Form 生成的 Markdown 正文拆成 {字段别名: 值}。"""
    fields: dict[str, str] = {}
    current = None
    buffer: list[str] = []

    def flush():
        if current is None:
            return
        value = _clean_value("\n".join(buffer))
        if value:
            fields.setdefault(current, value)
        elif current not in fields:
            fields[current] = ""

    for line in (body or "").splitlines():
        match = HEADING_RE.match(line)
        if match:
            flush()
            heading = match.group(1).strip().rstrip("：:").strip()
            current = HEADING_ALIASES.get(heading) or HEADING_ALIASES.get(heading.lower())
            buffer = []
            if current is None:
                current = "__ignored__"
            continue
        if current is not None:
            buffer.append(line)
    flush()
    fields.pop("__ignored__", None)
    return fields


def _coerce_payload(payload) -> dict:
    """接受文件路径文本 / JSON 字符串 / 字典，返回含 title、body、ref 的字典。"""
    if isinstance(payload, dict):
        data = payload
    else:
        text = (payload or "").strip()
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                data = {"body": text}
        else:
            data = {"body": text}
    if "issue" in data and isinstance(data["issue"], dict):
        data = data["issue"]
    return {
        "title": str(data.get("title") or "").strip(),
        "body": str(data.get("body") or ""),
        "ref": str(data.get("html_url") or data.get("url") or data.get("ref") or "").strip(),
        "labels": [str(label.get("name") if isinstance(label, dict) else label).lower()
                   for label in (data.get("labels") or [])],
    }


def detect_kind(payload: dict, fields: dict) -> str:
    if payload["labels"]:
        if any(label in BROKEN_LABELS or "broken" in label or "失效" in label for label in payload["labels"]):
            return "broken"
        if any(label in SUBMIT_LABELS or "submit" in label or "提交" in label for label in payload["labels"]):
            return "submit"
    if BROKEN_TITLE_RE.match(payload["title"]):
        return "broken"
    if SUBMIT_TITLE_RE.match(payload["title"]):
        return "submit"
    if fields.get("symptom"):
        return "broken"
    if fields.get("title") or fields.get("free_tier") or fields.get("origin"):
        return "submit"
    return "broken" if fields.get("url") else "submit"


def normalize_url(value: str) -> str:
    """校验 issue 里的资源链接：只接受 http/https，限长，拒绝空白与控制字符。空值返回 ""。"""
    url = (value or "").strip().strip("<>`").strip()
    if not url:
        return ""
    if not SCHEME_RE.match(url) and "." in url:
        url = "https://" + url
    if len(url) > MAX_URL_LENGTH:
        raise ValueError(f"资源链接过长（超过 {MAX_URL_LENGTH} 字符）")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise ValueError("资源链接包含空白或控制字符")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port
    except ValueError as exc:
        raise ValueError("资源链接格式无效，无法解析") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("资源链接只接受 http/https 链接")
    if parts.username or parts.password:
        raise ValueError("资源链接不能包含用户名或密码")
    if not host:
        raise ValueError("资源链接缺少主机名")
    return url


def parse_issue(payload, form: str = "auto") -> dict:
    """解析一条 issue，返回规范化反馈：kind=submit|broken。无效输入抛 ValueError。"""
    data = _coerce_payload(payload)
    fields = parse_issue_body(data["body"])
    kind = (form or "auto").strip().lower()
    if kind not in ("submit", "broken"):
        kind = detect_kind(data, fields)
    url = normalize_url(fields.get("url") or "")
    if not url:
        raise ValueError("issue 缺少有效的资源链接（需要「资源链接」字段）")
    result = {
        "kind": kind,
        "url": url,
        "ref": (data["ref"] or data["title"])[:300],
        "raw_title": data["title"][:MAX_TITLE_LENGTH],
        "category": (fields.get("category") or "").strip()[:100],
        "description": (fields.get("description") or "").strip()[:MAX_TEXT_LENGTH],
        "free_tier": (fields.get("free_tier") or "").strip()[:500],
        "origin": (fields.get("origin") or "").strip()[:300],
        "symptom": (fields.get("symptom") or "").strip()[:MAX_TEXT_LENGTH],
    }
    if kind == "submit":
        result["title"] = ((fields.get("title") or "").strip()
                           or data["title"].replace("[提交资源]", "").strip())[:MAX_TITLE_LENGTH]
    else:
        result["title"] = (fields.get("title") or "").strip()[:MAX_TITLE_LENGTH]
    return result


def is_form_issue(payload) -> bool:
    """是否是 Issue Forms 提交（按标签或标题前缀识别），用于过滤普通 issue。"""
    data = _coerce_payload(payload)
    for label in data["labels"]:
        if (label in BROKEN_LABELS or "broken" in label or "失效" in label
                or label in SUBMIT_LABELS or "submit" in label or "提交" in label):
            return True
    return bool(BROKEN_TITLE_RE.match(data["title"]) or SUBMIT_TITLE_RE.match(data["title"]))


def needs_ingest(payload) -> bool:
    """表单 issue 且尚未打上 ingested 标签时才处理（防止 labeled 事件重复触发）。"""
    data = _coerce_payload(payload)
    if INGEST_LABEL in data["labels"]:
        return False
    return is_form_issue(data)


def render_comment(result: dict) -> str:
    """把一次入库结果渲染成回复 issue 的 Markdown 评论。"""
    action = result.get("action") or ""
    parsed = result.get("parsed") if isinstance(result.get("parsed"), dict) else {}
    url = result.get("url") or ""
    title = result.get("title") or parsed.get("title") or ""
    if action == "created":
        lines = [f"✅ 已自动入库：**{title or url}**", "", f"- 链接：{url}",
                 "- 来源：`community`（社区提交）"]
    elif action == "updated":
        lines = [f"✅ 索引中已有该链接，已追加 `community` 来源记录：{url}"]
    elif action == "duplicate":
        lines = [f"ℹ️ 这条反馈此前已经处理过（同一链接的同类反馈），本次没有重复写入：{url}"]
    elif action == "marked_broken":
        count = result.get("broken_reports")
        suffix = f"，累计失效报告 {count} 次" if count else ""
        lines = [f"✅ 已记录失效反馈：{url} 已标记为 `reported_broken`{suffix}，评分会自动下调。"]
    elif action == "not_indexed":
        lines = [f"ℹ️ 已记录失效反馈，但该链接尚未收录在索引中：{url}。"
                 "如果它是新资源，欢迎用「提交资源」表单推荐。"]
    elif action == "error":
        lines = ["⚠️ 自动入库失败：" + (result.get("error") or "issue 内容无法解析"), "",
                 "请确认「资源链接」是有效的 http/https 链接（不超过 2048 字符），修正后可重新提交 issue。"]
    else:
        lines = ["ℹ️ 反馈已处理。"]
    lines += ["", "---", "由 Resource Radar 自动入库 workflow 处理；"
              "如结果有误，维护者可移除 `ingested` 标签后手动重跑或执行 `resource-radar feedback`。"]
    return "\n".join(lines) + "\n"


def ingest_issue(raw, catalog, form: str = "auto", force: bool = False) -> dict:
    """自动入库入口：闸门校验 → 解析 → 幂等写库，附带 comment 字段供 workflow 回帖。"""
    data = _coerce_payload(raw)
    if not force and not needs_ingest(data):
        return {"action": "ignored", "reason": "不是表单提交或已标记 ingested"}
    try:
        parsed = parse_issue(raw, form=form)
        result = catalog.apply_feedback(parsed)
        result["parsed"] = parsed
    except ValueError as exc:
        result = {"action": "error", "error": str(exc)}
    result["comment"] = render_comment(result)
    return result
