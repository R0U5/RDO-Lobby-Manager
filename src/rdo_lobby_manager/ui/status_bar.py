"""Bottom status bar: last action message, error colouring and quick Undo."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from rdo_lobby_manager import __version__
from rdo_lobby_manager.app import AppController
from rdo_lobby_manager.ui.theme import COLORS, font


class StatusBar(ctk.CTkFrame):
    """One-line feedback area with an optional Undo button."""

    def __init__(
        self,
        master: ctk.CTkFrame,
        *,
        controller: AppController,
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["sidebar"],
            corner_radius=0,
            height=44,
        )
        self._controller = controller
        self._undo_callback: Callable[[], None] | None = None

        self.grid_columnconfigure(1, weight=1)
        self.grid_propagate(False)

        self._dot = ctk.CTkLabel(
            self,
            text="●",
            font=font(10),
            text_color=COLORS["text_dim"],
            width=14,
        )
        self._dot.grid(row=0, column=0, padx=(18, 6), pady=10, sticky="w")

        self._message_label = ctk.CTkLabel(
            self,
            text="Ready.",
            anchor="w",
            font=font(12),
            text_color=COLORS["text_muted"],
        )
        self._message_label.grid(row=0, column=1, padx=(0, 8), pady=10, sticky="ew")

        self._undo_button = ctk.CTkButton(
            self,
            text="Undo",
            width=74,
            height=28,
            corner_radius=8,
            font=font(12, "bold"),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_undo,
        )

        self._version_label = ctk.CTkLabel(
            self,
            text=f"v{__version__}",
            font=font(11),
            text_color=COLORS["text_dim"],
        )
        self._version_label.grid(row=0, column=3, padx=(6, 18), pady=10, sticky="e")

    # --- Public API ---

    def refresh(self) -> None:
        """Kept for compatibility; the dashboard renders live status."""

    def _set(self, msg: str, color: str) -> None:
        self._message_label.configure(text=msg, text_color=COLORS["text"])
        self._dot.configure(text_color=color)

    def show_info(self, msg: str) -> None:
        self._set(msg, COLORS["info"])

    def show_success(self, msg: str) -> None:
        self._set(msg, COLORS["success"])

    def show_warning(self, msg: str) -> None:
        self._set(msg, COLORS["warning"])

    def show_error(self, msg: str) -> None:
        self._set(msg, COLORS["danger"])

    def show_undo(self, msg: str, callback: Callable[[], None]) -> None:
        """Show a neutral message with an Undo button."""
        self._undo_callback = callback
        self._set(msg, COLORS["info"])
        self._undo_button.grid(row=0, column=2, padx=(0, 4), pady=8, sticky="e")

    def hide_undo(self) -> None:
        self._undo_callback = None
        self._undo_button.grid_forget()

    # --- Internals ---

    def _on_undo(self) -> None:
        callback = self._undo_callback
        self.hide_undo()
        if callback is not None:
            callback()
