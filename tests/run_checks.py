# -*- coding: utf-8 -*-
"""
Isolation & receipt resolution checks for astrbot_plugin_agent_brief_sync.
"""

import asyncio
import importlib.util
import os
import sys
import tempfile
import types

sys.stdout.reconfigure(encoding="utf-8")

astrbot_mod = types.ModuleType("astrbot")
api_mod = types.ModuleType("astrbot.api")
event_mod = types.ModuleType("astrbot.api.event")
provider_mod = types.ModuleType("astrbot.api.provider")
star_mod = types.ModuleType("astrbot.api.star")


class _Logger:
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


api_mod.logger = _Logger()
event_mod.AstrMessageEvent = object
event_mod.filter = _Filter
provider_mod.ProviderRequest = object
star_mod.Context = object
star_mod.Star = _Star
star_mod.register = lambda *a, **kw: (lambda cls: cls)

sys.modules["astrbot"] = astrbot_mod
sys.modules["astrbot.api"] = api_mod
sys.modules["astrbot.api.event"] = event_mod
sys.modules["astrbot.api.provider"] = provider_mod
sys.modules["astrbot.api.star"] = star_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("agent_brief_sync", os.path.join(ROOT, "main.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class _DummyEvent:
    def __init__(self, private: bool, group_id: str, sender_id: str):
        self._private = private
        self._group_id = group_id
        self._sender_id = sender_id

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
            f.write("# Receipt")

        # (a) Empty whitelist denies all
        p_empty = mod.AgentBriefSyncPlugin(
            None, {"enabled": True, "brief_file_path": brief_path, "allowed_private_user_ids": []}
        )
        req0 = _DummyReq()
        await p_empty.on_llm_request(_DummyEvent(True, "", "10001"), req0)
        assert req0.system_prompt == "BASE", "Empty whitelist must deny all!"

        # Configured whitelist
        p = mod.AgentBriefSyncPlugin(
            None,
            {
                "enabled": True,
                "brief_file_path": brief_path,
                "journal_root_dir": os.path.join(tmp, "journals"),
                "allowed_private_user_ids": ["10001"],
            },
        )

        # (b) Whitelisted private user gets injected
        req1 = _DummyReq()
        await p.on_llm_request(_DummyEvent(True, "", "10001"), req1)
        assert "Agent Daily Context Sync" in req1.system_prompt

        # (c) Group chat with whitelisted user is denied
        req2 = _DummyReq()
        await p.on_llm_request(_DummyEvent(False, "99999", "10001"), req2)
        assert req2.system_prompt == "BASE"

        # (d) Non-whitelisted private user is denied
        req3 = _DummyReq()
        await p.on_llm_request(_DummyEvent(True, "", "20002"), req3)
        assert req3.system_prompt == "BASE"

        # (e) Latest receipt resolution
        card, md = p._resolve_latest_receipt()
        assert card is None and md == md_path

    print("[PASS] All AstrBot plugin isolation & receipt checks passed")


asyncio.run(main())
