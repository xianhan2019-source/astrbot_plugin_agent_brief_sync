# -*- coding: utf-8 -*-
"""
Isolation & receipt resolution checks for astrbot_plugin_agent_brief_sync v1.1.0.
"""

import asyncio
import importlib.util
import os
import sys
import tempfile
import types

sys.stdout.reconfigure(encoding="utf-8")

for mod_name in (
    "astrbot",
    "astrbot.api",
    "astrbot.api.event",
    "astrbot.api.provider",
    "astrbot.api.star",
    "astrbot.core",
    "astrbot.core.message",
    "astrbot.core.message.components",
    "astrbot.core.message.message_event_result",
    "astrbot.core.platform",
    "astrbot.core.platform.platform",
):
    sys.modules[mod_name] = types.ModuleType(mod_name)


class _Logger:
    def info(self, msg):
        pass

    def warning(self, msg):
        pass


class _Filter:
    @staticmethod
    def on_llm_request(priority=0):
        return lambda fn: fn

    @staticmethod
    def command(name):
        return lambda fn: fn


class _Star:
    def __init__(self, context):
        self.context = context


class _Plain:
    def __init__(self, text):
        self.text = text


class _Image:
    @staticmethod
    def fromFileSystem(path):
        return path


class _MessageChain:
    def __init__(self, components):
        self.components = components


class _PlatformStatus:
    RUNNING = "RUNNING"


sys.modules["astrbot.api"].logger = _Logger()
sys.modules["astrbot.api.event"].AstrMessageEvent = object
sys.modules["astrbot.api.event"].filter = _Filter
sys.modules["astrbot.api.provider"].ProviderRequest = object
sys.modules["astrbot.api.star"].Context = object
sys.modules["astrbot.api.star"].Star = _Star
sys.modules["astrbot.api.star"].register = lambda *a, **kw: (lambda cls: cls)
sys.modules["astrbot.core.message.components"].Image = _Image
sys.modules["astrbot.core.message.components"].Plain = _Plain
sys.modules["astrbot.core.message.message_event_result"].MessageChain = _MessageChain
sys.modules["astrbot.core.platform.platform"].PlatformStatus = _PlatformStatus

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("agent_brief_sync", os.path.join(ROOT, "main.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class _DummyEvent:
    def __init__(self, private: bool, group_id: str, sender_id: str, umo: str = ""):
        self._private = private
        self._group_id = group_id
        self._sender_id = sender_id
        self.unified_msg_origin = umo

    def is_private_chat(self):
        return self._private

    def get_group_id(self):
        return self._group_id

    def get_sender_id(self):
        return self._sender_id


class _DummyReq:
    def __init__(self):
        self.system_prompt = "BASE"


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        brief_path = os.path.join(tmp, "brief.md")
        with open(brief_path, "w", encoding="utf-8") as f:
            f.write("Today: worked on open-source skill.")

        journal_dir = os.path.join(tmp, "journals", "2026-11-24")
        os.makedirs(journal_dir, exist_ok=True)
        md_path = os.path.join(journal_dir, "journal_2026-11-24.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("```text\nRECEIPT #001\n```")

        p_empty = mod.AgentBriefSyncPlugin(
            None, {"enabled": True, "brief_file_path": brief_path, "allowed_private_user_ids": []}
        )
        req0 = _DummyReq()
        await p_empty.on_llm_request(_DummyEvent(True, "", "10001"), req0)
        assert req0.system_prompt == "BASE"

        p = mod.AgentBriefSyncPlugin(
            None,
            {
                "enabled": True,
                "brief_file_path": brief_path,
                "journal_root_dir": os.path.join(tmp, "journals"),
                "allowed_private_user_ids": ["10001"],
            },
        )

        req1 = _DummyReq()
        await p.on_llm_request(_DummyEvent(True, "", "10001", "default:FriendMessage:10001"), req1)
        assert "Agent Daily Context Sync" in req1.system_prompt

        req2 = _DummyReq()
        await p.on_llm_request(_DummyEvent(False, "99999", "10001"), req2)
        assert req2.system_prompt == "BASE"

        req3 = _DummyReq()
        await p.on_llm_request(_DummyEvent(True, "", "20002"), req3)
        assert req3.system_prompt == "BASE"

        d_str, md, card = p._resolve_latest_receipt()
        assert d_str == "2026-11-24" and card is None and md == md_path
        assert "RECEIPT #001" in p._extract_receipt_message(md, d_str)

    print("[PASS] All AstrBot plugin v1.1.0 isolation & receipt checks passed")


asyncio.run(main())
