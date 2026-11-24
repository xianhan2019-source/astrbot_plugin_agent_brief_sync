# -*- coding: utf-8 -*-
"""
AstrBot Plugin: Agent Brief & Progress Receipt Sync
Strict private-chat-only isolation:
- Denies all requests when allowed_private_user_ids is empty.
- Never injects in group chats or for non-whitelisted users.
- Supports /brief_status and /today_card (image card or paperless Markdown fallback).
"""

import os
import time
from datetime import datetime
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, register


@register(
    "astrbot_plugin_agent_brief_sync",
    "OpenSourceCommunity",
    "仅限私聊白名单用户的外部 Agent 日报静默注入与手账小票卡片查询插件",
    "1.0.0",
)
class AgentBriefSyncPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}

    def _is_allowed_private_event(self, event: AstrMessageEvent) -> bool:
        if not self.config.get("enabled", True):
            return False

        is_private_fn = getattr(event, "is_private_chat", None)
        is_private = bool(is_private_fn()) if callable(is_private_fn) else False

        get_group_fn = getattr(event, "get_group_id", None)
        group_id = str(get_group_fn() or "").strip() if callable(get_group_fn) else ""

        if not is_private or group_id:
            return False

        allowed = [
            str(x).strip()
            for x in (self.config.get("allowed_private_user_ids") or [])
            if str(x).strip()
        ]
        if not allowed:
            return False

        get_sender_fn = getattr(event, "get_sender_id", None)
        sender_id = str(get_sender_fn() or "").strip() if callable(get_sender_fn) else ""
        return bool(sender_id and sender_id in allowed)

    def _read_fresh_brief(self) -> tuple[str | None, float | None]:
        path = self.config.get("brief_file_path", "./data/agent_daily_brief.md")
        max_age_hours = int(self.config.get("max_age_hours", 18))

        if not path or not os.path.isfile(path):
            return None, None

        try:
            age_hours = (time.time() - os.path.getmtime(path)) / 3600.0
            if age_hours > max_age_hours:
                return None, age_hours
            with open(path, "r", encoding="utf-8") as f:
                content = f.read().strip()
            return (content or None), age_hours
        except OSError as e:
            logger.warning(f"[AgentBriefSync] Failed to read brief: {e}")
            return None, None

    def _resolve_latest_receipt(self) -> tuple[str | None, str | None]:
        """Returns (card_png_path, markdown_path) for today or the most recent available date."""
        root = self.config.get("journal_root_dir", "./data/daily_journals")
        if not root or not os.path.isdir(root):
            return None, None

        today_str = datetime.now().strftime("%Y-%m-%d")
        candidates = [today_str]
        try:
            subdirs = sorted(
                (d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))),
                reverse=True,
            )
            for d in subdirs:
                if d not in candidates:
                    candidates.append(d)
        except OSError:
            pass

        for d_str in candidates:
            day_dir = os.path.join(root, d_str)
            if not os.path.isdir(day_dir):
                continue
            card_path = os.path.join(day_dir, f"journal_{d_str}_card.png")
            md_path = os.path.join(day_dir, f"journal_{d_str}.md")
            card = card_path if os.path.isfile(card_path) else None
            md = md_path if os.path.isfile(md_path) else None
            if card or md:
                return card, md
        return None, None

    @filter.on_llm_request(priority=35)
    async def on_llm_request(self, event: AstrMessageEvent, req: ProviderRequest):
        if not self._is_allowed_private_event(event):
            return

        brief, _ = self._read_fresh_brief()
        if not brief:
            return

        hint = self.config.get(
            "injection_hint",
            "此乃主人今日跨端动态之背景感知，仅在谈及近况或日程时自然点破一二，切忌生硬复读。",
        )
        awareness_block = f"\n\n[Agent Daily Context Sync (Private Only)]\n{brief}\n[{hint}]"
        req.system_prompt = (getattr(req, "system_prompt", "") or "") + awareness_block

    @filter.command("brief_status")
    async def cmd_brief_status(self, event: AstrMessageEvent):
        if not self._is_allowed_private_event(event):
            return

        brief, age_hours = self._read_fresh_brief()
        if not brief:
            yield event.plain_result("当前暂无有效的 Agent 日报摘要（未生成或已过期）。")
            return
        yield event.plain_result(f"[Agent 日报状态]\n更新于: {age_hours:.2f} 小时前\n\n{brief}")

    @filter.command("today_card")
    async def cmd_today_card(self, event: AstrMessageEvent):
        if not self._is_allowed_private_event(event):
            return

        card_path, md_path = self._resolve_latest_receipt()
        if card_path and hasattr(event, "image_result"):
            yield event.image_result(card_path)
            return
        if md_path:
            try:
                with open(md_path, "r", encoding="utf-8") as f:
                    yield event.plain_result(f.read()[:1500])
                return
            except OSError:
                pass
        yield event.plain_result("暂无可用的进度手账小票。")
