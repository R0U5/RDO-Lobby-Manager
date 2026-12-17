"""Sidebar lobby list — brand header, saved-lobby cards and primary actions."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from tkinter import Event

import customtkinter as ctk

from rdo_lobby_manager.app import AppController
from rdo_lobby_manager.domain.lobby import Lobby
from rdo_lobby_manager.ui.theme import COLORS, font


class LobbyListPanel(ctk.CTkFrame):
    """Left sidebar showing saved lobbies as cards.

    Callbacks (passed by the parent window):
        on_select(name): fires when a lobby card is clicked
        on_create():     fires when "New Lobby" is clicked
        on_delete(name): fires when Delete is clicked
        on_edit(name):   fires when Edit is clicked
        on_apply(name):  fires when a card is double-clicked
        on_trash():      fires when the Trash button is clicked
    """

    SIDEBAR_WIDTH = 300

    def __init__(
        self,
        master: ctk.CTkFrame,
        *,
        controller: AppController,
        on_select: Callable[[str], None],
        on_create: Callable[[], None],
        on_delete: Callable[[str], None],
        on_edit: Callable[[str], None],
        on_apply: Callable[[str], None],
        on_trash: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["sidebar"],
            corner_radius=0,
            width=self.SIDEBAR_WIDTH,
        )
        self._controller = controller
        self._on_select = on_select
        self._on_create = on_create
        self._on_delete = on_delete
        self._on_edit = on_edit
        self._on_apply = on_apply
        self._on_trash = on_trash

        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._selected_name = ""
        self._rows: dict[str, ctk.CTkFrame] = {}
        self._cards: dict[str, list[ctk.CTkBaseClass]] = {}
        self._lobbies: dict[str, Lobby] = {}

        self._build_header()
        self._build_list()
        self._build_buttons()

    # --- Build ---

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=20, pady=(22, 6), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="RED DEAD ONLINE",
            font=font(10, "bold"),
            text_color=COLORS["accent"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="Lobby Manager",
            font=font(22, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=1, column=0, pady=(0, 0), sticky="w")

        section = ctk.CTkFrame(self, fg_color="transparent")
        section.grid(row=1, column=0, padx=20, pady=(14, 6), sticky="ew")
        section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            section,
            text="SAVED LOBBIES",
            font=font(10, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self._count_label = ctk.CTkLabel(
            section,
            text="0",
            font=font(10, "bold"),
            text_color=COLORS["text_muted"],
            fg_color=COLORS["pill"],
            corner_radius=8,
            width=26,
            height=18,
        )
        self._count_label.grid(row=0, column=1, sticky="e")

    def _build_list(self) -> None:
        self._listbox = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=COLORS["surface_hover"],
            scrollbar_button_hover_color=COLORS["accent"],
        )
        self._listbox.grid(row=2, column=0, padx=(12, 8), pady=(0, 6), sticky="nsew")
        self._listbox.grid_columnconfigure(0, weight=1)

    def _build_buttons(self) -> None:
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, padx=16, pady=(6, 16), sticky="ew")
        footer.grid_columnconfigure((0, 1), weight=1)

        self._new_button = ctk.CTkButton(
            footer,
            text="+  New Lobby",
            height=38,
            corner_radius=10,
            font=font(13, "bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=self._on_create,
        )
        self._new_button.grid(row=0, column=0, columnspan=2, pady=(0, 8), sticky="ew")

        self._edit_button = ctk.CTkButton(
            footer,
            text="Edit",
            height=32,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            text_color_disabled=COLORS["text_dim"],
            command=lambda: self._on_edit(self._selected_name),
            state="disabled",
        )
        self._edit_button.grid(row=1, column=0, padx=(0, 4), sticky="ew")

        self._delete_button = ctk.CTkButton(
            footer,
            text="Delete",
            height=32,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["danger_bg"],
            hover_color="#3a1c1c",
            text_color=COLORS["danger"],
            text_color_disabled=COLORS["text_dim"],
            command=self._handle_delete,
            state="disabled",
        )
        self._delete_button.grid(row=1, column=1, padx=(4, 0), sticky="ew")

        self._trash_button = ctk.CTkButton(
            footer,
            text="Trash",
            height=30,
            corner_radius=8,
            font=font(12),
            fg_color="transparent",
            hover_color=COLORS["surface_alt"],
            text_color=COLORS["text_muted"],
            command=self._on_trash,
        )
        self._trash_button.grid(row=2, column=0, columnspan=2, pady=(6, 0), sticky="ew")

    # --- Public API ---

    def refresh(self, *, active_lobby: str = "", selected: str | None = None) -> None:
        """Reload lobbies from the controller and re-render the cards."""
        try:
            lobbies = self._controller.list_lobbies()
        except Exception as exc:  # noqa: BLE001  -- keep the UI usable on corrupt data
            lobbies = []
            self._render_empty(f"Could not load lobbies:\n{exc}")
        try:
            trash_count = len(self._controller.list_trash())
        except Exception:  # noqa: BLE001
            trash_count = 0

        self._lobbies = {lobby.name: lobby for lobby in lobbies}
        previous = self._selected_name if selected is None else selected
        self._selected_name = previous if previous in self._lobbies else ""

        for child in self._listbox.winfo_children():
            child.destroy()
        self._rows.clear()
        self._cards.clear()

        self._count_label.configure(text=str(len(lobbies)))
        trash_text = f"Trash ({trash_count})" if trash_count else "Trash"
        self._trash_button.configure(text=trash_text)

        if not lobbies:
            if not self._listbox.winfo_children():
                self._render_empty("No saved lobbies yet.\nCreate one to get started.")
            self._sync_buttons()
            return

        for index, lobby in enumerate(lobbies):
            self._render_card(index, lobby, is_active=lobby.name == active_lobby)
        self._sync_buttons()

    def selected_name(self) -> str:
        """Return the currently-selected lobby name, or empty string."""
        return self._selected_name

    def select(self, name: str) -> None:
        """Programmatically select a lobby (no callback fired)."""
        self._selected_name = name if name in self._lobbies else ""
        self._sync_buttons()

    # --- Rendering ---

    def _render_empty(self, message: str) -> None:
        ctk.CTkLabel(
            self._listbox,
            text=message,
            font=font(12),
            text_color=COLORS["text_muted"],
            justify="center",
            wraplength=220,
        ).grid(row=0, column=0, padx=12, pady=28)

    def _render_card(self, index: int, lobby: Lobby, *, is_active: bool) -> None:
        selected = lobby.name == self._selected_name
        fg = COLORS["surface_alt"] if selected else COLORS["surface"]
        border = COLORS["accent"] if selected else COLORS["border"]

        card = ctk.CTkFrame(
            self._listbox,
            fg_color=fg,
            corner_radius=10,
            border_width=1,
            border_color=border,
        )
        card.grid(row=index, column=0, padx=2, pady=4, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, padx=12, pady=(10, 0), sticky="ew")
        top.grid_columnconfigure(0, weight=1)

        name_label = ctk.CTkLabel(
            top,
            text=lobby.name,
            font=font(13, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        )
        name_label.grid(row=0, column=0, sticky="w")

        widgets: list[ctk.CTkBaseClass] = [card, top, name_label]

        if is_active:
            badge = ctk.CTkLabel(
                top,
                text="ACTIVE",
                font=font(9, "bold"),
                text_color=COLORS["success"],
                fg_color=COLORS["success_bg"],
                corner_radius=6,
                padx=6,
                height=18,
            )
            badge.grid(row=0, column=1, sticky="e")
            widgets.append(badge)

        number_text = f"#{lobby.lobby_number}" if lobby.lobby_number != 1 else "#1"
        subtitle = ctk.CTkLabel(
            card,
            text=f"Passphrase  ••••••••   ·   Lobby {number_text}",
            font=font(11),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        subtitle.grid(row=1, column=0, padx=12, pady=(2, 10), sticky="w")
        widgets.append(subtitle)

        for widget in widgets:
            widget.bind("<Button-1>", lambda _e, n=lobby.name: self._handle_select(n))
            widget.bind(
                "<Double-Button-1>",
                lambda _e, n=lobby.name: self._handle_double_click(n),
            )
        with contextlib.suppress(Exception):
            card.configure(cursor="hand2")

        self._rows[lobby.name] = card
        self._cards[lobby.name] = widgets

    # --- Internals ---

    def _sync_buttons(self) -> None:
        has_selection = bool(self._selected_name)
        self._edit_button.configure(state="normal" if has_selection else "disabled")
        self._delete_button.configure(state="normal" if has_selection else "disabled")
        for name, widgets in self._cards.items():
            selected = name == self._selected_name
            fg = COLORS["surface_alt"] if selected else COLORS["surface"]
            border = COLORS["accent"] if selected else COLORS["border"]
            widgets[0].configure(fg_color=fg, border_color=border)

    def _handle_select(self, name: str) -> None:
        self._selected_name = name
        self._sync_buttons()
        self._on_select(name)

    def _handle_double_click(self, name: str) -> None:
        self._handle_select(name)
        self._on_apply(name)

    def _handle_delete(self) -> None:
        if self._selected_name:
            self._on_delete(self._selected_name)

    # Kept for backwards compatibility with older callers/tests.
    def _highlight_selection(self) -> None:
        self._sync_buttons()

    def bind_wheel(self, _event: Event | None = None) -> None:
        """No-op: CTkScrollableFrame handles mouse wheel itself."""
