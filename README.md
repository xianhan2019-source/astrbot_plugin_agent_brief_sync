# astrbot_plugin_agent_brief_sync

An **AstrBot v4** plugin that silently syncs sanitized daily context from external AI coding agents (Antigravity, Claude Code, Cursor, OpenClaw) into your bot's private-chat memory — with **strict private-chat whitelist isolation**.

## Features

- **Strict Privacy Isolation**:
  - Defaults to `allowed_private_user_ids: []` (safe deny-all until configured).
  - Never injects into group chats or non-whitelisted private chats.
- **Silent Context Injection**: Appends your sanitized daily brief via `@filter.on_llm_request(priority=35)` only when fresh (`max_age_hours`).
- **On-Demand Commands & Auto-Push (Private Whitelist Only)**:
  - `auto_push_receipt`: Automatically watches `journal_root_dir` and sends newly generated daily paperless receipts + card PNGs to `push_target_umos` (empty by default).
  - `/brief_status`: Inspect the currently loaded daily brief and its freshness.
  - `/today_card`: Fetch today's (or latest) paperless receipt text + thermal card image (`_card.png`).
  - `/push_receipt`: Manually trigger a proactive push to configured private targets.

## Installation

1. Clone or copy this folder into AstrBot's `data/plugins/` directory.
2. Reload plugins or restart AstrBot.
3. In AstrBot WebUI -> Plugin Settings -> add your IM user ID to `allowed_private_user_ids` and point `brief_file_path` / `journal_root_dir` to your [agent-progress-receipt-skill](https://github.com/xianhan2019-source/agent-progress-receipt-skill) output.
