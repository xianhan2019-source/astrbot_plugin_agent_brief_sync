# -*- coding: utf-8 -*-
"""
AstrBot Plugin: Agent Brief & Progress Receipt Sync
Strict private-chat-only isolation:
- Denies all requests when allowed_private_user_ids is empty.
- Never injects in group chats or for non-whitelisted users.
- Supports silent context injection, optional proactive private receipt push,
  and /brief_status, /today_card, /push_receipt commands.
"""

import asyncio
import json
import os
import re
import tempfile
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, register
from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.platform.platform import PlatformStatus


@register(
    "astrbot_plugin_agent_brief_sync",
    "OpenSourceCommunity",
    "仅限私聊白名单用户的外部 Agent 日报静默注入与手账小票自动推送插件",
    "1.1.0",
)
class AgentBriefSyncPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}
        self._watcher_task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    async def initialize(self):
        self._stop_event.clear()
        if self.config.get("enabled", True) and self.config.get("auto_push_receipt", False):
            self._watcher_task = asyncio.create_task(self._push_watcher_loop())
            logger.info("[AgentBriefSync] Started proactive receipt watcher loop.")

    async def terminate(self):
        self._stop_event.set()
        if self._watcher_task and not self._watcher_task.done():
            self._watcher_task.cancel()
            try:
                await self._watcher_task
            except asyncio.CancelledError:
                pass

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

    def _read_fresh_file(self, path: str, max_age_hours: int) -> tuple[str | None, float | None]:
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

    def _push_state_path(self) -> str:
        root = self.config.get("journal_root_dir", "./data/daily_journals")
        return os.path.join(root, "push_state.json")

    def _load_push_state(self) -> dict:
        path = self._push_state_path()
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"pushed_dates": [], "remembered_umos": []}

    def _save_push_state(self, state: dict) -> None:
        path = self._push_state_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    def _record_private_umo(self, event: AstrMessageEvent) -> None:
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        if not umo or "FriendMessage" not in umo:
            return
        state = self._load_push_state()
        umos = state.get("remembered_umos", [])
        if umo not in umos:
            umos.append(umo)
            state["remembered_umos"] = umos[-5:]
            try:
                self._save_push_state(state)
            except Exception:
                pass

    def _get_push_targets(self) -> list[str]:
        state = self._load_push_state()
        targets: list[str] = []
        for u in list(state.get("remembered_umos", [])) + list(self.config.get("push_target_umos") or []):
            u_str = str(u).strip()
            if u_str and u_str not in targets:
                targets.append(u_str)
        return targets

    def _resolve_latest_receipt(self) -> tuple[str | None, str | None, str | None]:
        """Returns (date_str, markdown_path, card_png_path) for the most recent available date."""
        root = self.config.get("journal_root_dir", "./data/daily_journals")
        if not root or not os.path.isdir(root):
            return None, None, None

        try:
            subdirs = sorted(
                (
                    d
                    for d in os.listdir(root)
                    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)
                    and os.path.isdir(os.path.join(root, d))
                ),
                reverse=True,
            )
        except OSError:
            return None, None, None

        for d_str in subdirs:
            day_dir = os.path.join(root, d_str)
            card_path = os.path.join(day_dir, f"journal_{d_str}_card.png")
            md_path = os.path.join(day_dir, f"journal_{d_str}.md")
            card = card_path if os.path.isfile(card_path) else None
            md = md_path if os.path.isfile(md_path) else None
            if card or md:
                return d_str, md, card
        return None, None, None

    @staticmethod
    def _extract_receipt_message(md_path: str | None, date_str: str) -> str:
        if not md_path or not os.path.isfile(md_path):
            return f"[Progress Receipt · {date_str}]"
        try:
            raw = open(md_path, "r", encoding="utf-8").read()
        except OSError:
            return f"[Progress Receipt · {date_str}]"
        m = re.search(r"```text\s*(.*?)\s*```", raw, re.DOTALL)
        if m:
            return f"[Daily Paperless Receipt · {date_str}]\n{m.group(1).strip()}"
        return raw[:1400]

    def _platform_ready(self, umo: str) -> bool:
        pm = getattr(self.context, "platform_manager", None)
        if pm is None or not hasattr(pm, "get_insts"):
            return True
        p_id = umo.split(":", 1)[0]
        for p in pm.get_insts():
            if p.meta().id == p_id:
                return getattr(p, "status", None) == PlatformStatus.RUNNING
        return False

    async def _send_receipt_to_targets(self, date_str: str, md_path: str | None, card_path: str | None) -> bool:
        targets = self._get_push_targets()
        if not targets:
            return False

        msg_text = self._extract_receipt_message(md_path, date_str)
        sent_any = False
        for umo in targets:
            if not self._platform_ready(umo):
                continue
            components = [Plain(msg_text)]
            if card_path and os.path.isfile(card_path):
                components.append(Image.fromFileSystem(card_path))
            try:
                await self.context.send_message(umo, MessageChain(components))
                sent_any = True
                logger.info(f"[AgentBriefSync] Pushed {date_str} receipt to {umo}")
            except Exception as e:
                logger.warning(f"[AgentBriefSync] Failed to push to {umo}: {e}")
        return sent_any

    async def _push_watcher_loop(self) -> None:
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=10)
            return
        except asyncio.TimeoutError:
            pass

        while not self._stop_event.is_set():
            try:
                if self.config.get("auto_push_receipt", False):
                    state = self._load_push_state()
                    d_str, md_path, card_path = self._resolve_latest_receipt()
                    pushed = state.get("pushed_dates", [])
                    if d_str and d_str not in pushed:
                        if await self._send_receipt_to_targets(d_str, md_path, card_path):
                            pushed.append(d_str)
                            state["pushed_dates"] = pushed[-60:]
                            state["last_pushed_at"] = datetime.now().isoformat()
                            self._save_push_state(state)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[AgentBriefSync] Watcher error: {e}")

            interval = max(20, int(self.config.get("push_check_interval_sec", 60)))
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    @filter.on_llm_request(priority=35)
    async def on_llm_request(self, event: AstrMessageEvent, req: ProviderRequest):
        if not self._is_allowed_private_event(event):
            return

        self._record_private_umo(event)
        max_age = int(self.config.get("max_age_hours", 24))
        brief, _ = self._read_fresh_file(
            self.config.get("brief_file_path", "./data/agent_daily_brief.md"), max_age
        )
        extra_path = str(self.config.get("extra_brief_file_path", "") or "").strip()
        extra, _ = (
            self._read_fresh_file(extra_path, max(max_age, 72)) if extra_path else (None, None)
        )

        sections = [s for s in (brief, extra) if s]
        if not sections:
            return

        hint = self.config.get(
            "injection_hint",
            "此乃主人今日跨端动态之背景感知，仅在谈及近况或日程时自然点破一二，切忌生硬复读。",
        )
        awareness_block = "\n\n[Agent Daily Context Sync (Private Only)]\n" + "\n\n".join(sections) + f"\n[{hint}]"
        req.system_prompt = (getattr(req, "system_prompt", "") or "") + awareness_block

    @filter.command("brief_status")
    async def cmd_brief_status(self, event: AstrMessageEvent):
        if not self._is_allowed_private_event(event):
            return

        brief, age_hours = self._read_fresh_file(
            self.config.get("brief_file_path", "./data/agent_daily_brief.md"),
            int(self.config.get("max_age_hours", 24)),
        )
        if not brief:
            yield event.plain_result("当前暂无有效的 Agent 日报摘要（未生成或已过期）。")
            return
        yield event.plain_result(f"[Agent 日报状态]\n更新于: {age_hours:.2f} 小时前\n\n{brief}")

    @filter.command("today_card")
    async def cmd_today_card(self, event: AstrMessageEvent):
        if not self._is_allowed_private_event(event):
            return

        d_str, md_path, card_path = self._resolve_latest_receipt()
        if not d_str:
            yield event.plain_result("暂无可用的进度手账小票。")
            return
        yield event.plain_result(self._extract_receipt_message(md_path, d_str))
        if card_path and hasattr(event, "image_result"):
            yield event.image_result(card_path)

    @filter.command("push_receipt")
    async def cmd_push_receipt(self, event: AstrMessageEvent):
        if not self._is_allowed_private_event(event):
            return

        self._record_private_umo(event)
        d_str, md_path, card_path = self._resolve_latest_receipt()
        if not d_str:
            yield event.plain_result("暂无可推送的手账小票。")
            return
        if await self._send_receipt_to_targets(d_str, md_path, card_path):
            state = self._load_push_state()
            pushed = state.get("pushed_dates", [])
            if d_str not in pushed:
                pushed.append(d_str)
                state["pushed_dates"] = pushed[-60:]
                self._save_push_state(state)
            yield event.plain_result(f"已推送 {d_str} 无纸化小票至私聊白名单。")
        else:
            yield event.plain_result("推送失败：请检查 push_target_umos 配置或平台在线状态。")
