"""Lobby editor card — edit the selected saved lobby and apply it to RDR2."""

from __future__ import annotations

from collections.abc import Callable
from tkinter import StringVar

import customtkinter as ctk

from rdo_lobby_manager.app import AppController
from rdo_lobby_manager.domain.lobby import Lobby
from rdo_lobby_manager.ui.theme import COLORS, font


class LobbyEditorPanel(ctk.CTkFrame):
    """Form for the currently selected saved lobby.

    Callbacks:
        on_apply():          user clicked "Apply to RDR2"
        on_update():         user clicked "Save Changes"
        on_delete(name):     user clicked "Delete"
    """

    def __init__(
        self,
        master: ctk.CTkFrame,
        *,
        controller: AppController,
        on_apply: Callable[[], None],
        on_update: Callable[[], None],
        on_delete: Callable[[str], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
        )
        self._controller = controller
        self._on_apply = on_apply
        self._on_update = on_update
        self._on_delete = on_delete

        self._loaded_name = ""
        self._loaded_number = 1
        self._loading = False

        self.grid_columnconfigure(0, weight=1)
        self._build_header()
        self._build_form()
        self._build_buttons()
        self.clear()

    # --- Build ---

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=20, pady=(16, 4), sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            header,
            text="Lobby Details",
            font=font(15, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self._state_label = ctk.CTkLabel(
            header,
            text="No lobby selected",
            font=font(11),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self._state_label.grid(row=0, column=1, padx=(12, 0), sticky="w")

    def _field_label(self, parent: ctk.CTkFrame, text: str, row: int, col: int) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            font=font(11, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=row, column=col, padx=(0, 10), pady=(0, 4), sticky="w")

    def _build_form(self) -> None:
        form = ctk.CTkFrame(self, fg_color="transparent")
        form.grid(row=1, column=0, padx=20, pady=(6, 0), sticky="ew")
        form.grid_columnconfigure(0, weight=3)
        form.grid_columnconfigure(1, weight=1)

        # Row 0: Name + Lobby number
        self._field_label(form, "NAME", 0, 0)
        self._field_label(form, "LOBBY NUMBER", 0, 1)

        self._name_var = StringVar(value="")
        self._name_entry = ctk.CTkEntry(
            form,
            textvariable=self._name_var,
            height=36,
            corner_radius=8,
            font=font(13),
            fg_color=COLORS["bg"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            placeholder_text="Lobby name",
        )
        self._name_entry.grid(row=1, column=0, padx=(0, 10), pady=(0, 10), sticky="ew")

        self._number_var = StringVar(value="1")
        self._number_menu = ctk.CTkOptionMenu(
            form,
            values=[str(i) for i in range(1, 33)],
            variable=self._number_var,
            height=36,
            corner_radius=8,
            font=font(13),
            dropdown_font=font(12),
            fg_color=COLORS["bg"],
            button_color=COLORS["surface_alt"],
            button_hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            dropdown_fg_color=COLORS["surface_alt"],
            dropdown_hover_color=COLORS["surface_hover"],
            dropdown_text_color=COLORS["text"],
        )
        self._number_menu.grid(row=1, column=1, pady=(0, 10), sticky="ew")

        # Row 2: Passphrase
        self._field_label(form, "PASSPHRASE", 2, 0)

        pass_row = ctk.CTkFrame(form, fg_color="transparent")
        pass_row.grid(row=3, column=0, columnspan=2, pady=(0, 10), sticky="ew")
        pass_row.grid_columnconfigure(0, weight=1)

        self._pass_var = StringVar(value="")
        self._pass_entry = ctk.CTkEntry(
            pass_row,
            textvariable=self._pass_var,
            show="•",
            height=36,
            corner_radius=8,
            font=font(13),
            fg_color=COLORS["bg"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            placeholder_text="Shared lobby passphrase (1–256 characters)",
        )
        self._pass_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        self._show_pass = False
        self._show_button = ctk.CTkButton(
            pass_row,
            text="Show",
            width=72,
            height=36,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._toggle_pass_visibility,
        )
        self._show_button.grid(row=0, column=1, sticky="e")

        # Row 4: Notes
        self._field_label(form, "NOTES (PRIVATE — SAVED ON THIS PC ONLY)", 4, 0)
        self._notes_text = ctk.CTkTextbox(
            form,
            height=68,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["bg"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            wrap="word",
        )
        self._notes_text.grid(row=5, column=0, columnspan=2, pady=(0, 4), sticky="ew")

        self._hint_label = ctk.CTkLabel(
            form,
            text="Friends need the same passphrase and lobby number. Passphrases are case- and space-sensitive.",
            font=font(11),
            text_color=COLORS["text_dim"],
            anchor="w",
            justify="left",
        )
        self._hint_label.grid(row=6, column=0, columnspan=2, pady=(2, 0), sticky="w")

        self._name_entry.bind("<KeyRelease>", self._mark_dirty)
        self._pass_entry.bind("<KeyRelease>", self._mark_dirty)
        self._notes_text.bind("<KeyRelease>", self._mark_dirty)
        self._number_menu.configure(command=lambda _v: self._mark_dirty())

    def _build_buttons(self) -> None:
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, padx=20, pady=(14, 18), sticky="ew")
        row.grid_columnconfigure(0, weight=1)

        self._delete_button = ctk.CTkButton(
            row,
            text="Delete",
            width=86,
            height=38,
            corner_radius=10,
            font=font(12),
            fg_color="transparent",
            hover_color=COLORS["danger_bg"],
            text_color=COLORS["danger"],
            text_color_disabled=COLORS["text_dim"],
            command=self._handle_delete,
        )
        self._delete_button.grid(row=0, column=0, sticky="w")

        self._update_button = ctk.CTkButton(
            row,
            text="Save Changes",
            width=130,
            height=38,
            corner_radius=10,
            font=font(13),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            text_color_disabled=COLORS["text_dim"],
            command=self._on_update,
        )
        self._update_button.grid(row=0, column=1, padx=(0, 8), sticky="e")

        self._apply_button = ctk.CTkButton(
            row,
            text="Apply to RDR2",
            width=160,
            height=38,
            corner_radius=10,
            font=font(13, "bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            text_color_disabled=COLORS["text_dim"],
            command=self._on_apply,
        )
        self._apply_button.grid(row=0, column=2, sticky="e")

    # --- Public API ---

    def load_lobby(self, lobby: Lobby) -> None:
        """Populate the form from a Lobby and enable the buttons."""
        self._loading = True
        self._loaded_name = lobby.name
        self._loaded_number = lobby.lobby_number
        self._name_var.set(lobby.name)
        self._number_var.set(str(lobby.lobby_number))
        self._pass_var.set(lobby.passphrase)
        self._notes_text.delete("1.0", "end")
        self._notes_text.insert("1.0", lobby.notes)
        self._set_enabled(True)
        self._state_label.configure(text="Selected lobby", text_color=COLORS["text_muted"])
        self._loading = False

    def clear(self) -> None:
        """Empty the form and disable the buttons."""
        self._loading = True
        self._loaded_name = ""
        self._loaded_number = 1
        self._name_var.set("")
        self._number_var.set("1")
        self._pass_var.set("")
        self._notes_text.delete("1.0", "end")
        self._set_enabled(False)
        self._state_label.configure(
            text="Select a lobby from the sidebar or create a new one",
            text_color=COLORS["text_dim"],
        )
        self._loading = False

    def get_original_name(self) -> str:
        return self._loaded_name

    def get_lobby_from_form(self) -> Lobby | None:
        """Return a Lobby built from the form, or None if invalid."""
        lobby, _error = self.validate_form()
        return lobby

    def validate_form(self) -> tuple[Lobby | None, str]:
        """Validate the form and return (lobby, error_message)."""
        if not self._loaded_name and not self._name_var.get().strip():
            return None, "Select a lobby first."
        passphrase = self._pass_var.get()
        notes = self._notes_text.get("1.0", "end-1c")
        try:
            number = int(self._number_var.get())
        except (TypeError, ValueError):
            number = 0
        try:
            lobby = Lobby(
                name=self._name_var.get(),
                passphrase=passphrase,
                notes=notes,
                lobby_number=number,
            )
        except Exception as exc:  # noqa: BLE001  -- validation message shown inline
            return None, str(exc)
        return lobby, ""

    # --- Internals ---

    def _set_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self._name_entry.configure(state=state)
        self._pass_entry.configure(state=state)
        self._number_menu.configure(state=state)
        self._notes_text.configure(state=state)
        self._show_button.configure(state=state)
        self._update_button.configure(state=state)
        self._apply_button.configure(state=state)
        self._delete_button.configure(state=state)

    def _mark_dirty(self, _event: object | None = None) -> None:
        if self._loading or not self._loaded_name:
            return
        self._state_label.configure(text="Unsaved changes", text_color=COLORS["warning"])

    def _toggle_pass_visibility(self) -> None:
        self._show_pass = not self._show_pass
        self._pass_entry.configure(show="" if self._show_pass else "•")
        self._show_button.configure(text="Hide" if self._show_pass else "Show")

    def _handle_delete(self) -> None:
        if self._loaded_name:
            self._on_delete(self._loaded_name)
