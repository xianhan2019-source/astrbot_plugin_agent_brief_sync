# astrbot_plugin_agent_brief_sync

An **AstrBot v4** plugin that silently syncs sanitized daily context from external AI coding agents (Antigravity, Claude Code, Cursor, OpenClaw) into your bot's private-chat memory — with **strict private-chat whitelist isolation**.

## Features

- **Strict Privacy Isolation**:
  - Defaults to `allowed_private_user_ids: []` (safe deny-all until configured).
  - Never injects into group chats or non-whitelisted private chats.
- **Silent Context Injection**: Appends your sanitized daily brief via `@filter.on_llm_request(priority=35)` only when fresh (`max_age_hours`).
- **On-Demand Commands (Private Whitelist Only)**:
  - `/brief_status`: Inspect the currently loaded daily brief and its freshness.
  - `/today_card`: Fetch today's (or latest) thermal receipt card image (`_card.png`), or automatically fall back to the Paperless Markdown Receipt (`journal_YYYY-MM-DD.md`).

## Installation

1. Clone or copy this folder into AstrBot's `data/plugins/` directory.
2. Reload plugins or restart AstrBot.
3. In AstrBot WebUI -> Plugin Settings -> add your IM user ID to `allowed_private_user_ids` and point `brief_file_path` / `journal_root_dir` to your [agent-progress-receipt-skill](https://github.com/xianhan2019-source/agent-progress-receipt-skill) output.
