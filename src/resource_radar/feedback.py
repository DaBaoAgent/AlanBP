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

NO_RESPONSE = "_no response_"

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


def parse_issue(payload, form: str = "auto") -> dict:
    """解析一条 issue，返回规范化反馈：kind=submit|broken。无效输入抛 ValueError。"""
    data = _coerce_payload(payload)
    fields = parse_issue_body(data["body"])
    kind = (form or "auto").strip().lower()
    if kind not in ("submit", "broken"):
        kind = detect_kind(data, fields)
    url = (fields.get("url") or "").strip()
    if url and "://" not in url and "." in url:
        url = "https://" + url
    if not url:
        raise ValueError("issue 缺少有效的资源链接（需要「资源链接」字段）")
    result = {
        "kind": kind,
        "url": url,
        "ref": data["ref"] or data["title"][:120],
        "raw_title": data["title"],
        "category": (fields.get("category") or "").strip(),
        "description": (fields.get("description") or "").strip(),
        "free_tier": (fields.get("free_tier") or "").strip(),
        "origin": (fields.get("origin") or "").strip(),
        "symptom": (fields.get("symptom") or "").strip(),
    }
    if kind == "submit":
        result["title"] = (fields.get("title") or "").strip() or data["title"].replace("[提交资源]", "").strip()
    else:
        result["title"] = (fields.get("title") or "").strip()
    return result
