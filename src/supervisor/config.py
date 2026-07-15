import os
from pathlib import Path

import yaml
from pydantic import BaseModel


class ProjectConfig(BaseModel):
    name: str
    path: str
    tmux_session: str
    runner: str = "claude"  # "claude" | "codex"


class Settings(BaseModel):
    slack_bot_token: str
    slack_app_token: str
    slack_channel_id: str
    supervisor_host: str = "127.0.0.1"
    supervisor_port: int = 8765
    projects: dict[str, ProjectConfig]


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "projects.yml"


def load_settings() -> Settings:
    with CONFIG_PATH.open() as f:
        data = yaml.safe_load(f) or {}
    projects = {p["name"]: ProjectConfig(**p) for p in data.get("projects", [])}
    return Settings(
        slack_bot_token=os.environ["SLACK_BOT_TOKEN"],
        slack_app_token=os.environ["SLACK_APP_TOKEN"],
        slack_channel_id=os.environ["SLACK_CHANNEL_ID"],
        supervisor_host=os.environ.get("SUPERVISOR_HOST", "127.0.0.1"),
        supervisor_port=int(os.environ.get("SUPERVISOR_PORT", "8765")),
        projects=projects,
    )


def find_project_by_cwd(settings: Settings, cwd: str) -> ProjectConfig | None:
    if not cwd:
        return None
    target = Path(cwd).expanduser().resolve()
    for p in settings.projects.values():
        root = Path(p.path).expanduser().resolve()
        if target == root or root in target.parents:
            return p
    return None
