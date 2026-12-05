"""Local owner management, using the same workflows as the command-line interface."""

import asyncio
import json
import re
import threading
import time
from typing import Any, ClassVar

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    OptionList,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)
from textual.widgets.option_list import Option

from brain.interfaces import clipboard, interaction, management_actions
from brain.interfaces.command_registry import COMMANDS, LOCAL_COMMANDS
from brain.interfaces.response import Envelope
from brain.onboarding import management

# Screen layout only; execution and authority come from the shared operations.
PANELS: dict[str, list[tuple[Any, ...]]] = {
    "Setup": [
        ("Start or resume setup", "setup"),
        ("AI onboarding prompt", "handoff"),
        ("Onboarding progress", "onboarding"),
        ("Finish onboarding", "onboarding_finish"),
        ("Preview AI connections", "setup_ai", {"preview": True}),
        ("Configure AI connections", "setup_ai"),
    ],
    "Home": [
        ("Refresh status", "onboarding"),
        ("Open Obsidian", "vault open"),
        ("Open Atlas dashboard", "dashboard open"),
        ("Run diagnostics", "doctor"),
    ],
    "Vault": [
        ("Locate a moved vault", "vault locate"),
        ("Switch or create a vault", "vault switch"),
        ("Open Obsidian", "vault open"),
        ("Disconnect; keep notes", "disconnect"),
        ("Delete vault folder", "vault delete"),
    ],
    "Permissions": [
        ("Pending chat decisions", "review list"),
        ("Current permissions", "permissions show"),
        ("Approval rules", "permissions matrix"),
    ],
    "Backups": [
        ("Create encrypted backup", "backup create"),
        ("List known backups", "backup list"),
        ("Restore a backup", "backup restore"),
        ("Delete a backup", "backup delete"),
    ],
    "Settings": [
        ("Change preferences", "settings edit"),
        ("Configuration choices", "configuration options"),
        ("Current permissions", "permissions show"),
        ("Current dial", "dial show"),
        ("Available commands and input forms", "command form"),
    ],
    "Maintenance": [
        ("Archive a record", "archive"),
        ("Delete a record", "delete"),
        ("Forget a record and historical copies", "forget record"),
        ("Choose reset scope", "reset"),
        ("Clear content; keep setup", "reset content"),
        ("Start vault over", "reset vault"),
        ("Reset settings", "reset settings"),
        ("Restart onboarding", "reset onboarding"),
        ("Clear search caches", "reset cache"),
        ("Reset everything", "reset everything"),
        ("Recover interrupted operation", "recover"),
        ("Check vault", "check"),
        ("Rebuild search index", "index rebuild"),
        ("View change history", "history"),
    ],
}


class PromptScreen(ModalScreen[str | None]):
    BINDINGS: ClassVar = [("escape", "cancel", "Cancel")]

    def __init__(self, label: str, *, secret: bool = False) -> None:
        super().__init__()
        self.label = label
        self.secret = secret

    def compose(self) -> ComposeResult:
        with Vertical(id="prompt-box"):
            yield Static("PRIVATE INPUT" if self.secret else "YOUR CHOICE", id="prompt-title")
            yield Static(self.label, id="prompt-label", markup=False)
            yield Input(password=self.secret, id="answer")
            yield Static(
                "This value stays private and is never added to the activity log."
                if self.secret
                else "Enter to continue. Escape to cancel.",
                id="prompt-hint",
            )
            with Horizontal(id="prompt-buttons"):
                yield Button("Continue", variant="primary", id="continue")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Input.Submitted)
    @on(Button.Pressed, "#continue")
    def submit(self) -> None:
        value = self.query_one(Input).value
        self.query_one(Input).value = ""
        self.dismiss(value)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.query_one(Input).value = ""
        self.dismiss(None)


class PlanScreen(ModalScreen[bool]):
    """An inspectable preview with separate tabs for each consequence."""

    BINDINGS: ClassVar = [("escape", "cancel", "Cancel")]

    def __init__(self, preview: dict[str, Any]) -> None:
        super().__init__()
        self.preview = preview

    def compose(self) -> ComposeResult:
        with Vertical(id="plan-box"):
            yield Static(
                f"Review: {self.preview['operation']}\n"
                f"Vault: {self.preview.get('vault') or 'None configured'}",
                id="plan-heading",
                markup=False,
            )
            counts = [
                f"{len(self.preview.get(key, []))} {key}" for key in ("remove", "replace", "keep")
            ]
            yield Static("  /  ".join(counts), id="plan-counts", markup=False)
            with TabbedContent(id="plan-tabs"):
                for key, label in (
                    ("remove", "Will remove"),
                    ("replace", "Will replace"),
                    ("keep", "Will keep"),
                ):
                    with TabPane(label, id="plan-" + key):
                        yield DataTable(id="files-" + key, cursor_type="row", zebra_stripes=True)
            yield Static(self.preview.get("notice", ""), id="plan-notice", markup=False)
            with Horizontal(id="plan-buttons"):
                yield Button("Continue to confirmation", id="plan-continue", variant="primary")
                yield Button("Cancel", id="plan-cancel")

    def on_mount(self) -> None:
        for key in ("remove", "replace", "keep"):
            table = self.query_one("#files-" + key, DataTable)
            table.add_columns("#", "File or item")
            for number, value in enumerate(self.preview.get(key, []), 1):
                table.add_row(str(number), Text(str(value)))
            if not self.preview.get(key):
                table.add_row("", "No items in this category")

    @on(Button.Pressed, "#plan-continue")
    def accept(self) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#plan-cancel")
    def action_cancel(self) -> None:
        self.dismiss(False)


class HandoffScreen(ModalScreen[None]):
    """Keep the AI prompt selectable and provide a native clipboard action."""

    BINDINGS: ClassVar = [
        ("escape", "close", "Close"),
        Binding("ctrl+c", "copy_prompt", "Copy prompt", priority=True),
        Binding("ctrl+a", "select_prompt", "Select all", priority=True),
    ]

    def __init__(self, prompt: str, project: str) -> None:
        super().__init__()
        self.prompt, self.project = prompt, project

    def compose(self) -> ComposeResult:
        with Vertical(id="handoff-box"):
            yield Static("Continue with your AI assistant", id="handoff-title")
            yield Static(
                f"Open this project in your AI coding app:\n{self.project}",
                id="handoff-project",
                markup=False,
            )
            yield Static("Copy the prompt below and paste it into your AI chat.", id="handoff-help")
            yield TextArea(
                self.prompt,
                read_only=True,
                show_line_numbers=False,
                highlight_cursor_line=False,
                id="handoff-text",
            )
            yield Static(
                "Use Copy prompt, or select the text. Escape closes this screen.",
                id="copy-status",
                markup=False,
            )
            with Horizontal(id="handoff-buttons"):
                yield Button("Copy prompt", variant="primary", id="copy-prompt")
                yield Button("Select all", id="select-prompt")
                yield Button("Close", id="close-handoff")

    def on_mount(self) -> None:
        self.set_class(self.app.size.height < 30, "short-handoff")
        self.query_one("#copy-prompt", Button).focus()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 30, "short-handoff")

    @on(Button.Pressed, "#copy-prompt")
    async def action_copy_prompt(self) -> None:
        status = self.query_one("#copy-status", Static)
        app = self.app
        copied = await asyncio.to_thread(clipboard.copy_text, self.prompt)
        if not self.is_mounted:
            return
        if copied:
            status.set_classes("copied")
            status.update("Copied to your system clipboard. Paste it into your AI chat.")
        else:
            app.copy_to_clipboard(self.prompt)
            status.set_classes("copy-requested")
            status.update(
                "Terminal copy requested. Try pasting. If it fails, "
                "use Select all and your terminal's Copy command."
            )

    @on(Button.Pressed, "#select-prompt")
    def action_select_prompt(self) -> None:
        area = self.query_one("#handoff-text", TextArea)
        area.focus()
        area.select_all()

    @on(Button.Pressed, "#close-handoff")
    def action_close(self) -> None:
        self.dismiss(None)


class DetailScreen(ModalScreen[None]):
    BINDINGS: ClassVar = [("escape", "close", "Close")]

    def __init__(self, details: str) -> None:
        super().__init__()
        self.details = details

    def compose(self) -> ComposeResult:
        with Vertical(id="detail-box"):
            with VerticalScroll(id="detail-body"):
                yield Static(self.details, markup=False)
            yield Button("Close details", id="close-details", variant="primary")

    @on(Button.Pressed, "#close-details")
    def action_close(self) -> None:
        self.dismiss(None)


SECTION_COPY = {
    "Home": ("Overview", "Your installation, next step and everyday actions."),
    "Setup": ("Setup & onboarding", "Prepare your vault, connect your AI and track what remains."),
    "Vault": (
        "Vault & connections",
        "Open, reconnect or change the vault used by this installation.",
    ),
    "Permissions": (
        "Permissions & chat decisions",
        "Inspect pending proposals and the rules used by your connected assistant.",
    ),
    "Backups": ("Backups & recovery", "Keep a verified copy and restore into a separate folder."),
    "Settings": (
        "Preferences & permissions",
        "Understand and change your preferences.",
    ),
    "Maintenance": (
        "Maintenance & reset",
        "Check health, maintain records and choose a precise reset scope.",
    ),
}
GUIDANCE = {
    "setup": "Continue from the unfinished setup step. Passwords are entered privately here.",
    "handoff": "Show the prompt to copy into your AI app for CV-first onboarding.",
    "onboarding": "Read the current stage, unfinished items and next step. No records change.",
    "onboarding_finish": (
        "Complete onboarding after all required answers and approvals are resolved."
    ),
    "doctor": "Inspect installation and vault health, then read the recommended next steps.",
    "vault open": "Launch the connected vault in Obsidian without changing its contents.",
    "dashboard open": "Open Atlas in your browser. Completed onboarding is required.",
    "vault locate": "Find an existing vault that was moved. Your old location is not deleted.",
    "vault switch": (
        "Choose another folder to create, adopt or connect. The previous vault stays intact."
    ),
    "disconnect": (
        "Keep your notes and remove this installation's connection and generated integrations."
    ),
    "vault delete": (
        "Remove the connected vault folder and binding. Inspect the exact preview first."
    ),
    "backup create": (
        "Create and verify an encrypted copy outside the vault, using a private password."
    ),
    "backup list": (
        "List backups registered by this installation and show whether their files still exist."
    ),
    "backup restore": (
        "Restore an encrypted backup into a new folder. Your current vault stays connected."
    ),
    "backup delete": "Remove one explicitly chosen registered backup. Your vault is kept.",
    "settings edit": "Choose preferences using guided options. Changes wait for owner review.",
    "command form": (
        "Advanced tools: inspect registered engine commands and provide their arguments."
    ),
    "reset": "Compare reset scopes before deciding what should be removed and what should remain.",
    "reset content": (
        "Clear standard content folders and local history while keeping your core setup."
    ),
    "reset vault": (
        "Restore starter files in the same folder. Personal content and secrets are removed."
    ),
    "reset settings": (
        "Revisit permissions and preferences. Notes, credentials and personal answers remain."
    ),
    "reset onboarding": "Restart the onboarding interview while keeping existing notes for review.",
    "reset cache": (
        "Clear rebuildable search data. Notes, settings, credentials and history remain."
    ),
    "reset everything": (
        "Remove this vault and installation connection. Software and external backups remain."
    ),
    "recover": (
        "Restore the pre-operation state after interrupted management work, "
        "checking for later edits."
    ),
    "delete": "Remove an exact record. Historical copies remain unless you choose to forget it.",
    "forget record": (
        "Remove a record and matching historical copies. Review the wider history impact first."
    ),
    "archive": (
        "Move a supported record out of active use while retaining its contents and history."
    ),
}
DESTRUCTIVE = {
    "delete",
    "forget record",
    "vault delete",
    "backup delete",
    "reset content",
    "reset vault",
    "reset everything",
}


OUTCOMES = {
    "Completed": ("SUCCESS", "#75e2a1", "success"),
    "Needs attention": ("FAILED", "#ff8f91", "failed"),
    "Cancelled": ("CANCELLED", "#ffd18a", "cancelled"),
    "Completed with warnings": ("WARNING", "#ffd18a", "warning"),
    "Awaiting review": ("PENDING REVIEW", "#ffd18a", "pending"),
    "Working": ("RUNNING", "#80c7ff", "running"),
}


def action_description(name: str) -> str:
    command = COMMANDS.get(name) or LOCAL_COMMANDS.get(name)
    return GUIDANCE.get(name, command.description if command else "View this local control.")


def action_kind(name: str) -> str:
    if name in DESTRUCTIVE:
        return "REMOVAL / PREVIEW FIRST"
    if name in {
        "settings edit",
        "setup_ai",
        "onboarding_finish",
        "disconnect",
        "reset settings",
        "reset onboarding",
    }:
        return "OWNER CHOICE"
    if name in {"setup", "backup create", "backup restore"}:
        return "GUIDED / PRIVATE INPUT"
    return "LOCAL CONTROL"


class ActionCard(Vertical):
    def __init__(self, label: str, name: str, button_id: str, *, disabled: bool = False) -> None:
        super().__init__(classes="action-card" + (" destructive" if name in DESTRUCTIVE else ""))
        self.label, self.command, self.button_id = label, name, button_id
        self.unavailable = disabled

    def compose(self) -> ComposeResult:
        yield Button(
            self.label,
            id=self.button_id,
            disabled=self.unavailable,
            tooltip=action_description(self.command),
        )
        yield Static(action_description(self.command), classes="action-description", markup=False)
        yield Static(action_kind(self.command), classes="action-kind", markup=False)


class ManagementApp(App[None]):
    TITLE = "UniBrain"
    SUB_TITLE = "Local control center"
    CSS_PATH = "management_app.tcss"
    BINDINGS: ClassVar = [
        ("ctrl+q", "quit", "Quit"),
        ("f5", "refresh", "Refresh"),
        ("slash", "search", "Find action"),
        ("ctrl+l", "clear_output", "Clear output"),
        ("ctrl+o", "toggle_output", "Output"),
        ("f6", "expand_output", "Expand output"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.actions: dict[str, tuple[str, dict[str, Any]]] = {}
        self.labels: dict[str, str] = {}
        self.sections: dict[str, str] = {}
        for panel, actions in PANELS.items():
            for label, name, *args in actions:
                key = f"action-{len(self.actions)}"
                self.actions[key] = (name, args[0] if args else {})
                self.labels[key], self.sections[key] = label, panel
        self.busy = False
        self.section = "Setup"
        self.selected: str | None = None
        self.snapshot: dict[str, Any] = {}
        self.prompt_context = ""
        self.session_count = 0
        self.started_at = 0.0
        self.current_operation = ""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Grid(id="summary"):
            for key in ("state", "progress", "approvals", "session"):
                yield Static("Checking…", id="metric-" + key, classes="metric", markup=False)
        with Horizontal(id="workbench"):
            with Vertical(id="sidebar"):
                yield Static("WORKSPACE", id="sidebar-title")
                yield OptionList(
                    *(
                        Option(f"{SECTION_COPY[name][0] if name == 'Home' else name}", id=name)
                        for name in PANELS
                    ),
                    id="navigation",
                    markup=False,
                )
                yield Static(
                    (
                        "Local owner session\n\nTab / Shift+Tab: move\nEnter: select\n/: find an "
                        "action\nF5: refresh status"
                    ),
                    id="sidebar-note",
                )
            with Vertical(id="workspace"):
                yield Select(
                    [(SECTION_COPY[name][0], name) for name in PANELS],
                    value=self.section,
                    allow_blank=False,
                    id="mobile-nav",
                )
                yield Static("", id="section-heading", markup=False)
                yield Static("Checking your installation…", id="status", markup=False)
                with Horizontal(id="toolbar"):
                    yield Input(
                        placeholder="Find an action across all sections…", id="action-search"
                    )
                    yield Button("Details", id="details-button")
                    yield Button("Refresh", id="refresh-button")
                with Horizontal(id="body"), VerticalScroll(id="actions-scroll"):
                    yield Grid(id="actions-grid")
                    yield Static(
                        "No matching actions. Try a different word or clear the search.",
                        id="empty-search",
                        markup=False,
                    )
            with Vertical(id="output-pane"):
                with TabbedContent(id="output-tabs"):
                    with TabPane("Output", id="output-tab"):
                        yield RichLog(id="activity", wrap=True, markup=False, highlight=False)
                    with TabPane("Session", id="session-tab"):
                        yield DataTable(id="session-table", cursor_type="row", zebra_stripes=True)
                    with TabPane("Details", id="details-tab"), VerticalScroll(id="inspector"):
                        yield Static("ACTION DETAILS", classes="inspector-label")
                        yield Static("", id="selected-action", markup=False)
                        yield Static("", id="selected-description", markup=False)
                        yield Static("", id="selected-effect", markup=False)
                        yield Static("NEXT STEP", classes="inspector-label")
                        yield Static("Checking…", id="next-step", markup=False)
                        yield Static("", id="section-notes", markup=False)
                yield Static(
                    "Ready. Select an action to begin.", id="operation-status", markup=False
                )
        yield Footer()

    async def on_mount(self) -> None:
        self.query_one("#output-pane").border_title = "Output & results"
        self.query_one("#navigation", OptionList).highlighted = list(PANELS).index(self.section)
        self.query_one("#session-table", DataTable).add_columns("Action", "Result", "Time")
        self.apply_size(self.size.width, self.size.height)
        await self.render_actions()
        self.action_refresh()

    def on_resize(self, event: events.Resize) -> None:
        self.apply_size(event.size.width, event.size.height)

    def apply_size(self, width: int, height: int) -> None:
        # Keep the workspace responsive even while a private prompt covers it.
        screen = self.screen_stack[0]
        screen.set_class(width < 120, "compact")
        screen.set_class(width < 108, "stacked")
        screen.set_class(width >= 108, "side-output")
        screen.set_class(width < 92, "small")
        screen.set_class(width < 72, "narrow")
        screen.set_class(height < 32, "short")

    @on(OptionList.OptionSelected, "#navigation")
    async def navigate(self, event: OptionList.OptionSelected) -> None:
        if event.option.id:
            await self.change_section(event.option.id)

    @on(Select.Changed, "#mobile-nav")
    async def mobile_navigate(self, event: Select.Changed) -> None:
        if isinstance(event.value, str) and event.value in PANELS:
            await self.change_section(event.value)

    async def change_section(self, section: str) -> None:
        self.section = section
        with self.prevent(Input.Changed, Select.Changed):
            self.query_one("#action-search", Input).value = ""
            self.query_one("#mobile-nav", Select).value = section
        self.query_one("#navigation", OptionList).highlighted = list(PANELS).index(section)
        await self.render_actions()

    @on(Input.Changed, "#action-search")
    async def filter_actions(self) -> None:
        await self.render_actions()

    async def render_actions(self) -> None:
        query = self.query_one("#action-search", Input).value.strip().casefold()
        matching = [
            key
            for key, (name, _) in self.actions.items()
            if (
                query
                and query in f"{self.labels[key]} {name} {action_description(name)}".casefold()
            )
            or (not query and self.sections[key] == self.section)
        ]
        grid = self.query_one("#actions-grid", Grid)
        await grid.remove_children()
        if matching:
            await grid.mount(
                *(
                    ActionCard(self.labels[key], self.actions[key][0], key, disabled=self.busy)
                    for key in matching
                )
            )
        self.query_one("#empty-search").display = not matching
        heading, description = SECTION_COPY[self.section]
        if query:
            heading, description = "Find an action", f"{len(matching)} matches across all sections"
        self.query_one("#section-heading", Static).update(
            Text.assemble((heading + "\n", "bold #edf5ff"), (description, "#91a7c1"))
        )
        self.query_one("#section-notes", Static).update(
            "Each action uses the same UniBrain engine as the CLI.\n\n"
            "Removal actions show a preview before confirmation. "
            "Passwords stay out of the activity log."
        )
        if matching:
            self.select_action(matching[0])

    @on(events.DescendantFocus)
    def inspect_focus(self, event: events.DescendantFocus) -> None:
        if event.widget.id in self.actions:
            self.select_action(event.widget.id)

    def select_action(self, key: str) -> None:
        self.selected = key
        name, _ = self.actions[key]
        self.query_one("#selected-action", Static).update(self.labels[key])
        self.query_one("#selected-description", Static).update(action_description(name))
        effect = (
            "This can remove information. Review the file list and backup choice before confirming."
            if name in DESTRUCTIVE
            else (
                "Your choice is collected locally. Existing validation and owner "
                "permissions still apply."
            )
            if action_kind(name) == "OWNER CHOICE"
            else (
                "Run this action to see its result below. Selecting or searching "
                "does not execute it."
            )
        )
        self.query_one("#selected-effect", Static).update(effect)

    def action_search(self) -> None:
        self.query_one("#action-search", Input).focus()

    def action_clear_output(self) -> None:
        if not self.busy:
            self.query_one("#activity", RichLog).clear()

    def action_toggle_output(self) -> None:
        self.screen_stack[0].remove_class("output-expanded")
        self.screen_stack[0].toggle_class("output-hidden")

    def action_expand_output(self) -> None:
        self.screen_stack[0].remove_class("output-hidden")
        self.screen_stack[0].toggle_class("output-expanded")

    @on(Button.Pressed, "#details-button")
    def show_details(self) -> None:
        name = self.actions[self.selected][0] if self.selected else "onboarding"
        label = self.labels[self.selected] if self.selected else "Installation"
        self.push_screen(
            DetailScreen(
                f"{label}\n\n{action_description(name)}\n\n"
                f"Current stage: {self.snapshot.get('stage', 'checking')}\n"
                f"Vault: {self.snapshot.get('vault') or 'None configured'}\n\n"
                f"Next step\n{self.snapshot.get('next_action', '')}"
            )
        )

    @on(Button.Pressed, "#refresh-button")
    def action_refresh(self) -> None:
        self.refresh_state()

    @work(thread=True, exclusive=True, group="status")
    def refresh_state(self) -> None:
        state = management.state()
        self.call_from_thread(self.update_state, state)

    def update_state(self, state: dict[str, Any]) -> None:
        self.snapshot = state
        stage = str(state.get("stage", "unknown")).replace("-", " ").title()
        complete, total = state.get("complete"), state.get("total")
        progress = f"{complete} / {total}" if complete is not None and total else "Not available"
        pending = state.get("pending_approvals")
        if pending is None and state.get("ready"):
            pending = "Open Approvals"
        metrics = {
            "state": f"INSTALLATION\n{stage}",
            "progress": f"ONBOARDING\n{progress}",
            "approvals": f"OWNER REVIEW\n{pending if pending is not None else 'Check Approvals'}",
            "session": f"THIS SESSION\n{self.session_count} actions run",
        }
        for key, text in metrics.items():
            self.query_one("#metric-" + key, Static).update(text)
        self.query_one("#status", Static).update(
            f"{stage}  |  {state.get('vault') or 'No vault configured'}"
        )
        self.query_one("#next-step", Static).update(state.get("next_action", "Choose an action."))
        if not self.busy and not self.current_operation:
            self.query_one("#operation-status", Static).update(
                f"{stage}. "
                + (
                    "Ready for your next action."
                    if state.get("ready")
                    else "Open Setup or Details for the next step."
                )
            )

    def tell(self, text: str, *, outcome: str | None = None) -> None:
        if re.search(r"(?m)^\d+\.", text):
            self.prompt_context = text
        self.call_from_thread(self.write_log, text, outcome)

    def write_log(self, text: str, outcome: str | None = None) -> None:
        color = OUTCOMES[outcome][1] if outcome in OUTCOMES else "#dce6f5"
        self.query_one("#activity", RichLog).write(Text(text, style=color))

    def show_outcome(self, outcome: str, detail: str) -> None:
        label, color, css_class = OUTCOMES[outcome]
        status = self.query_one("#operation-status", Static)
        status.set_classes("result-" + css_class)
        status.update(Text.assemble((label + "\n", f"bold {color}"), (detail, color)))

    def ask(self, label: str, *, secret: bool = False) -> str:
        done = threading.Event()
        answer: list[str | None] = []

        def accept(value: str | None) -> None:
            answer.append(value)
            done.set()

        if not secret and self.prompt_context:
            label = self.prompt_context + "\n\n" + label
        self.prompt_context = ""
        self.call_from_thread(self.push_screen, PromptScreen(label, secret=secret), accept)
        while not done.wait(0.2):
            if not self.is_running:
                raise ValueError("Management closed; the operation was cancelled.")
        if not answer or answer[0] is None:
            raise ValueError("Cancelled. No further changes were made.")
        return answer[0]

    def review(self, preview: dict[str, Any]) -> bool:
        done = threading.Event()
        answer = []

        def accept(value: bool | None) -> None:
            answer.append(bool(value))
            done.set()

        self.call_from_thread(self.push_screen, PlanScreen(preview), accept)
        while not done.wait(0.2):
            if not self.is_running:
                return False
        return bool(answer and answer[0])

    def handoff(self, prompt: str, project: str) -> None:
        done = threading.Event()
        self.call_from_thread(
            self.push_screen, HandoffScreen(prompt, project), lambda _: done.set()
        )
        while not done.wait(0.2):
            if not self.is_running:
                return

    @on(Button.Pressed)
    def handle_action(self, event: Button.Pressed) -> None:
        if event.button.id not in self.actions or self.busy:
            return
        name, args = self.actions[event.button.id]
        self.begin_operation(name)
        self.perform(name, dict(args))

    @work(thread=True, exclusive=True, group="operation")
    def perform(self, name: str, args: dict[str, Any]) -> None:
        outcome = "Completed"
        self.call_from_thread(self.begin_operation, name)
        try:
            with interaction.use(self):
                management.require_owner()
                self.tell(f"\n{name}")
                result = (
                    self.command_form()
                    if name == "command form"
                    else management_actions.run(name, args)
                )
                outcome = "Completed" if result["ok"] else "Needs attention"
                data = result["data"]
                if isinstance(data, dict):
                    if data.get("cancelled"):
                        outcome = "Cancelled"
                    elif (
                        result["ok"] and data.get("proposal_id") and data.get("applied") is not True
                    ):
                        outcome = "Awaiting review"
                if result["ok"] and result["warnings"] and outcome == "Completed":
                    outcome = "Completed with warnings"
                self.tell(
                    management_actions.describe(result),
                    outcome=outcome if not result["ok"] or outcome == "Cancelled" else None,
                )
                for warning in result["warnings"]:
                    self.tell(warning["message"], outcome="Completed with warnings")
        except Exception as exc:
            outcome = "Cancelled" if str(exc).startswith("Cancelled") else "Needs attention"
            # Keep passwords and input values out of diagnostics.
            self.tell(
                str(exc)
                if isinstance(exc, (ValueError, OSError))
                else "The operation could not finish. Run diagnostics or recover if needed.",
                outcome=outcome,
            )
        finally:
            self.call_from_thread(self.finished, outcome)

    def begin_operation(self, name: str) -> None:
        if not self.busy:
            self.started_at = time.monotonic()
        self.busy = True
        self.screen_stack[0].remove_class("output-hidden")
        self.current_operation = name
        for button in self.query(".action-card Button"):
            button.disabled = True
        self.show_outcome("Working", name)
        self.query_one("#output-tabs", TabbedContent).active = "output-tab"

    def finished(self, outcome: str = "Completed") -> None:
        elapsed = time.monotonic() - self.started_at if self.started_at else 0
        self.session_count += 1
        label, color, _ = OUTCOMES[outcome]
        self.query_one("#session-table", DataTable).add_row(
            self.current_operation, Text(label, style=f"bold {color}"), f"{elapsed:.1f}s"
        )
        self.busy = False
        for button in self.query(".action-card Button"):
            button.disabled = False
        self.show_outcome(outcome, f"{self.current_operation} / {elapsed:.1f}s")
        self.write_log(f"{label}  {self.current_operation} / {elapsed:.1f}s", outcome)
        self.query_one("#metric-session", Static).update(
            f"THIS SESSION\n{self.session_count} actions run"
        )
        self.action_refresh()

    def command_form(self) -> Envelope:
        """Schema-driven forms for engine commands, without duplicate argument declarations."""
        from brain.interfaces.dispatch import input_schema

        available = {
            name: cmd
            for name, cmd in COMMANDS.items()
            if not name.startswith("secret ") and name not in {"generate instructions"}
        }
        self.tell(
            "Available engine commands:\n"
            + "\n".join(f"{name}: {cmd.description}" for name, cmd in available.items())
        )
        name = self.ask("Command name (see the list below)").strip()
        if name not in available:
            raise ValueError("Choose one of the listed engine commands.")
        schema = input_schema(available[name])
        self.tell(json.dumps(schema, indent=2))
        raw = self.ask("Arguments as a JSON object; use {} for defaults")
        args = json.loads(raw)
        if not isinstance(args, dict):
            raise ValueError("Arguments must be a JSON object.")
        if self.ask(f"Run {name} with the displayed arguments? Type RUN to continue") != "RUN":
            raise ValueError("Cancelled.")
        return management_actions.run(name, args)


def catalog() -> dict[str, str]:
    """Common metadata for management search/discovery; layouts remain explicit."""
    return {name: cmd.description for name, cmd in {**COMMANDS, **LOCAL_COMMANDS}.items()}
