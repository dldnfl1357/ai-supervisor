import subprocess


def has_session(name: str) -> bool:
    r = subprocess.run(
        ["tmux", "has-session", "-t", name],
        capture_output=True,
    )
    return r.returncode == 0


def new_session(name: str, cwd: str, command: str | None = None) -> None:
    subprocess.run(
        ["tmux", "new-session", "-d", "-s", name, "-c", cwd],
        check=True,
    )
    if command:
        send_keys(name, command, enter=True)


def send_keys(name: str, text: str, enter: bool = True) -> bool:
    if not has_session(name):
        return False
    args = ["tmux", "send-keys", "-t", name, text]
    if enter:
        args.append("Enter")
    subprocess.run(args, check=True)
    return True


def submit_prompt(name: str, text: str) -> bool:
    """Send a text prompt to a TUI (Claude/Codex) and force submit.

    Codex/Claude TUIs read tmux-injected input via bracketed paste, so the
    first trailing Enter is treated as a newline inside the composer. Sending
    a second Enter after a short pause commits the message.
    """
    import time

    if not has_session(name):
        return False
    subprocess.run(["tmux", "send-keys", "-t", name, text, "Enter"], check=True)
    time.sleep(0.3)
    subprocess.run(["tmux", "send-keys", "-t", name, "Enter"], check=True)
    return True


def capture_pane(name: str, lines: int = 200) -> str | None:
    if not has_session(name):
        return None
    r = subprocess.run(
        ["tmux", "capture-pane", "-t", name, "-p", "-S", f"-{lines}"],
        capture_output=True,
        text=True,
    )
    return r.stdout if r.returncode == 0 else None
