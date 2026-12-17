"""Main application window — modern dark dashboard with sidebar lobby list."""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import StringVar, filedialog, messagebox

import customtkinter as ctk

from rdo_lobby_manager import __version__
from rdo_lobby_manager.app import AppController
from rdo_lobby_manager.domain.lobby import Lobby
from rdo_lobby_manager.ui.dialogs import InstallPickerDialog, NewLobbyDialog, TrashDialog
from rdo_lobby_manager.ui.lobby_editor import LobbyEditorPanel
from rdo_lobby_manager.ui.lobby_list import LobbyListPanel
from rdo_lobby_manager.ui.status_bar import StatusBar
from rdo_lobby_manager.ui.theme import COLORS, font

APP_VERSION = __version__


class MainWindow(ctk.CTk):
    """Root application window.

    Layout:
        ┌───────────────┬──────────────────────────────────────┐
        │  Sidebar      │  Header: Dashboard + game status     │
        │  (lobbies)    │  Hero card: current session/actions  │
        │               │  Lobby editor card                   │
        │               │  Install & settings card             │
        ├───────────────┼──────────────────────────────────────┤
        │               │  Status bar (messages + Undo)        │
        └───────────────┴──────────────────────────────────────┘
    """

    def __init__(self, controller: AppController) -> None:
        super().__init__()
        self.controller = controller

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("RDO Lobby Manager")
        width = max(1020, controller.settings.window_width)
        height = max(700, controller.settings.window_height)
        self.geometry(f"{width}x{height}")
        self.minsize(1020, 700)
        self.configure(fg_color=COLORS["bg"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_menu()
        self._build_layout()
        self._bind_shortcuts()
        self._refresh_all(initial=True)

        if controller.auto_detected_on_startup and controller.is_rdr2_configured:
            self.after(
                150,
                lambda: self.status_bar.show_success(
                    f"Auto-detected RDR2 at {controller.settings.rdr2_path}"
                ),
            )

    # --- Layout ---

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0, minsize=LobbyListPanel.SIDEBAR_WIDTH)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)

        self.list_panel = LobbyListPanel(
            self,
            controller=self.controller,
            on_select=self._on_lobby_selected,
            on_create=self._on_create_lobby,
            on_delete=self._on_delete_lobby,
            on_edit=self._on_edit_lobby,
            on_apply=self._on_apply_lobby_by_name,
            on_trash=self._on_trash,
        )
        self.list_panel.grid(row=0, column=0, rowspan=2, sticky="nsew")

        self._main = ctk.CTkFrame(self, fg_color="transparent")
        self._main.grid(row=0, column=1, padx=(26, 26), pady=(20, 12), sticky="nsew")
        self._main.grid_columnconfigure(0, weight=1)
        self._main.grid_rowconfigure(1, weight=0)
        self._main.grid_rowconfigure(2, weight=1)

        self._build_header(self._main)
        self._build_hero(self._main)

        self.editor_panel = LobbyEditorPanel(
            self._main,
            controller=self.controller,
            on_apply=self._on_apply_from_editor,
            on_update=self._on_save_from_editor,
            on_delete=self._on_delete_lobby,
        )
        self.editor_panel.grid(row=2, column=0, pady=(16, 0), sticky="ew")

        self._build_settings(self._main)

        self.status_bar = StatusBar(self, controller=self.controller)
        self.status_bar.grid(row=1, column=1, sticky="ew")

    def _build_header(self, parent: ctk.CTkFrame) -> None:
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.grid(row=0, column=0, pady=(0, 16), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            titles,
            text="Dashboard",
            font=font(26, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            titles,
            text="Private lobby control for Red Dead Online",
            font=font(12),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")

        self._game_pill = ctk.CTkFrame(
            right,
            fg_color=COLORS["surface"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
        )
        self._game_pill.grid(row=0, column=0, padx=(0, 10), sticky="e")
        self._game_dot = ctk.CTkLabel(
            self._game_pill, text="●", font=font(10), text_color=COLORS["text_dim"], width=12
        )
        self._game_dot.grid(row=0, column=0, padx=(12, 4), pady=7)
        self._game_pill_text = ctk.CTkLabel(
            self._game_pill, text="Game closed", font=font(12), text_color=COLORS["text_muted"]
        )
        self._game_pill_text.grid(row=0, column=1, padx=(0, 12), pady=7)

        ctk.CTkButton(
            right,
            text="Change Game Folder",
            height=34,
            corner_radius=10,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_set_rdr2_directory,
        ).grid(row=0, column=1, sticky="e")

    def _build_hero(self, parent: ctk.CTkFrame) -> None:
        hero = ctk.CTkFrame(
            parent,
            fg_color=COLORS["surface"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
        )
        hero.grid(row=1, column=0, sticky="ew")
        hero.grid_columnconfigure(0, weight=1)

        body = ctk.CTkFrame(hero, fg_color="transparent")
        body.grid(row=0, column=0, padx=22, pady=(18, 18), sticky="ew")
        body.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            body,
            text="CURRENT SESSION",
            font=font(10, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self._hero_title = ctk.CTkLabel(
            body,
            text="Public lobby",
            font=font(26, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        )
        self._hero_title.grid(row=1, column=0, pady=(2, 4), sticky="w")

        self._hero_desc = ctk.CTkLabel(
            body,
            text="",
            font=font(12),
            text_color=COLORS["text_muted"],
            anchor="w",
            justify="left",
            wraplength=620,
        )
        self._hero_desc.grid(row=2, column=0, sticky="w")

        self._chips = ctk.CTkFrame(body, fg_color="transparent")
        self._chips.grid(row=3, column=0, pady=(12, 0), sticky="w")
        self._chip_pass = self._make_chip(self._chips, 0)
        self._chip_number = self._make_chip(self._chips, 1)
        self._chip_unique = self._make_chip(self._chips, 2)
        self._chip_backup = self._make_chip(self._chips, 3)
        self._hero_passphrase = ""
        self._passphrase_visible = False
        self._pass_reveal_button = self._make_chip_button(
            self._chips, 4, "Show", self._on_toggle_passphrase
        )
        self._pass_copy_button = self._make_chip_button(
            self._chips, 5, "Copy", self._on_copy_passphrase
        )

        actions = ctk.CTkFrame(hero, fg_color="transparent")
        actions.grid(row=0, column=1, padx=(12, 22), pady=(18, 18), sticky="e")

        self._apply_selected_button = ctk.CTkButton(
            actions,
            text="Apply Selected Lobby",
            width=200,
            height=44,
            corner_radius=10,
            font=font(13, "bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            text_color_disabled=COLORS["text_dim"],
            command=self._on_apply_from_editor,
        )
        self._apply_selected_button.grid(row=0, column=0, sticky="ew")

        self._go_public_button = ctk.CTkButton(
            actions,
            text="Go Public",
            width=200,
            height=36,
            corner_radius=10,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            text_color_disabled=COLORS["text_dim"],
            command=self._on_go_public,
        )
        self._go_public_button.grid(row=1, column=0, pady=(8, 0), sticky="ew")

        ctk.CTkLabel(
            actions,
            text="Restart RDR2 after changing lobbies",
            font=font(10),
            text_color=COLORS["text_dim"],
        ).grid(row=2, column=0, pady=(8, 0))

    @staticmethod
    def _make_chip(parent: ctk.CTkFrame, col: int) -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            parent,
            text="",
            font=font(11, "bold"),
            text_color=COLORS["text"],
            fg_color=COLORS["pill"],
            corner_radius=8,
            height=24,
            padx=10,
        )
        label.grid(row=0, column=col, padx=(0, 8), sticky="w")
        return label

    @staticmethod
    def _make_chip_button(
        parent: ctk.CTkFrame, col: int, text: str, command: Callable[[], None]
    ) -> ctk.CTkButton:
        button = ctk.CTkButton(
            parent,
            text=text,
            width=48,
            height=24,
            corner_radius=8,
            font=font(10, "bold"),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=command,
        )
        button.grid(row=0, column=col, padx=(0, 6), sticky="w")
        return button

    def _render_passphrase_chip(self) -> None:
        if self._passphrase_visible:
            self._chip_pass.configure(text=f"Passphrase: {self._hero_passphrase}")
            self._pass_reveal_button.configure(text="Hide")
        else:
            self._chip_pass.configure(text="Passphrase: ••••••••")
            self._pass_reveal_button.configure(text="Show")

    def _on_toggle_passphrase(self) -> None:
        if not self._hero_passphrase:
            return
        self._passphrase_visible = not self._passphrase_visible
        self._render_passphrase_chip()

    def _on_copy_passphrase(self) -> None:
        if not self._hero_passphrase:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(self._hero_passphrase)
            self.update_idletasks()
        except Exception:  # noqa: BLE001 -- clipboard can be unavailable
            self.status_bar.show_error("Could not copy the passphrase to the clipboard.")
            return
        self.status_bar.show_success("Passphrase copied to the clipboard.")

    def _build_settings(self, parent: ctk.CTkFrame) -> None:
        card = ctk.CTkFrame(
            parent,
            fg_color=COLORS["surface"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.grid(row=3, column=0, pady=(16, 0), sticky="ew")
        card.grid_columnconfigure(0, weight=3)
        card.grid_columnconfigure(1, weight=2)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, padx=20, pady=(16, 4), sticky="ew")
        ctk.CTkLabel(
            header,
            text="Install & Settings",
            font=font(15, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        # Left: game folder
        left = ctk.CTkFrame(card, fg_color="transparent")
        left.grid(row=1, column=0, padx=(20, 12), pady=(6, 18), sticky="nsew")
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left,
            text="GAME FOLDER",
            font=font(11, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self._path_label = ctk.CTkLabel(
            left,
            text="",
            font=font(12),
            text_color=COLORS["text"],
            anchor="w",
            justify="left",
            wraplength=430,
        )
        self._path_label.grid(row=1, column=0, pady=(4, 6), sticky="w")
        self._path_note = ctk.CTkLabel(
            left,
            text="",
            font=font(11),
            text_color=COLORS["warning"],
            anchor="w",
        )
        self._path_note.grid(row=2, column=0, sticky="w")

        path_buttons = ctk.CTkFrame(left, fg_color="transparent")
        path_buttons.grid(row=3, column=0, pady=(8, 0), sticky="w")
        ctk.CTkButton(
            path_buttons,
            text="Change Folder…",
            height=32,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_set_rdr2_directory,
        ).grid(row=0, column=0, padx=(0, 8))
        ctk.CTkButton(
            path_buttons,
            text="Auto-detect",
            height=32,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_auto_detect,
        ).grid(row=0, column=1)

        # Uniqueness and backup controls
        right = ctk.CTkFrame(card, fg_color="transparent")
        right.grid(row=1, column=1, padx=(12, 20), pady=(6, 18), sticky="nsew")
        right.grid_columnconfigure(0, weight=1)

        unique_row = ctk.CTkFrame(right, fg_color="transparent")
        unique_row.grid(row=0, column=0, sticky="ew")
        unique_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            unique_row,
            text="EXTRA UNIQUENESS",
            font=font(11, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self._unique_var = StringVar(value="0")
        self._unique_menu = ctk.CTkOptionMenu(
            unique_row,
            values=[str(i) for i in range(0, 11)],
            variable=self._unique_var,
            width=76,
            height=30,
            corner_radius=8,
            font=font(12),
            dropdown_font=font(12),
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["surface_hover"],
            button_hover_color=COLORS["accent"],
            text_color=COLORS["text"],
            dropdown_fg_color=COLORS["surface_alt"],
            dropdown_hover_color=COLORS["surface_hover"],
            dropdown_text_color=COLORS["text"],
            command=self._on_extra_uniqueness,
        )
        self._unique_menu.grid(row=0, column=1, sticky="e")
        ctk.CTkLabel(
            right,
            text="Adds an extra token to the lobby files. Friends must use the same value. Applies on next apply.",
            font=font(10),
            text_color=COLORS["text_dim"],
            anchor="w",
            justify="left",
            wraplength=320,
        ).grid(row=1, column=0, pady=(4, 10), sticky="w")

        backup_row = ctk.CTkFrame(right, fg_color="transparent")
        backup_row.grid(row=2, column=0, sticky="ew")
        backup_row.grid_columnconfigure(0, weight=1)
        self._backup_label = ctk.CTkLabel(
            backup_row,
            text="",
            font=font(11),
            text_color=COLORS["text_muted"],
            anchor="w",
            justify="left",
            wraplength=240,
        )
        self._backup_label.grid(row=0, column=0, sticky="w")
        self._clear_backup_button = ctk.CTkButton(
            backup_row,
            text="Clear Backup",
            width=98,
            height=28,
            corner_radius=8,
            font=font(11),
            fg_color="transparent",
            hover_color=COLORS["danger_bg"],
            text_color=COLORS["danger"],
            text_color_disabled=COLORS["text_dim"],
            command=self._on_clear_backup,
        )
        self._clear_backup_button.grid(row=0, column=1, padx=(8, 0), sticky="e")

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)
        self.configure(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(
            label="Set RDR2 Folder…", accelerator="Ctrl+O", command=self._on_set_rdr2_directory
        )
        file_menu.add_command(
            label="Auto-detect RDR2", accelerator="Ctrl+D", command=self._on_auto_detect
        )
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)

        lobby_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Lobby", menu=lobby_menu)
        lobby_menu.add_command(
            label="New Lobby…", accelerator="Ctrl+N", command=self._on_create_lobby
        )
        lobby_menu.add_command(
            label="Apply Selected Lobby",
            accelerator="Ctrl+Enter",
            command=self._on_apply_from_editor,
        )
        lobby_menu.add_command(label="Go Public", command=self._on_go_public)
        lobby_menu.add_separator()
        lobby_menu.add_command(label="Trash…", accelerator="Ctrl+T", command=self._on_trash)
        lobby_menu.add_separator()
        lobby_menu.add_command(label="Clear Backup", command=self._on_clear_backup)

        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self._on_about)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-n>", lambda _e: self._shortcut(self._on_create_lobby))
        self.bind("<Control-o>", lambda _e: self._shortcut(self._on_set_rdr2_directory))
        self.bind("<Control-d>", lambda _e: self._shortcut(self._on_auto_detect))
        self.bind("<Control-t>", lambda _e: self._shortcut(self._on_trash))
        self.bind("<Control-Return>", lambda _e: self._shortcut(self._on_apply_from_editor))
        self.bind("<Control-s>", lambda _e: self._shortcut(self._on_save_from_editor))
        self.bind("<F5>", lambda _e: self._shortcut(self._refresh_all))

    @staticmethod
    def _shortcut(callback) -> str:
        callback()
        return "break"

    # --- Actions: install ---

    def _on_set_rdr2_directory(self) -> None:
        path = filedialog.askdirectory(
            parent=self, title="Select Red Dead Redemption 2 folder", mustexist=True
        )
        if not path:
            return
        ok, msg = self.controller.set_rdr2_path(path)
        self.status_bar.show_success(msg) if ok else self.status_bar.show_error(msg)
        self._refresh_all()

    def _on_auto_detect(self) -> None:
        candidates = [c for c in self.controller.detect_installs() if c.is_valid]
        if not candidates:
            self.status_bar.show_warning(
                "Could not auto-detect RDR2. Use Change Folder to pick it manually."
            )
            return
        selected: Path | None = candidates[0].path
        if len(candidates) > 1:
            dialog = InstallPickerDialog(self, candidates=candidates)
            self.wait_window(dialog)
            selected = dialog.result
        if selected is None:
            return
        ok, msg = self.controller.set_rdr2_path(str(selected))
        self.status_bar.show_success(msg) if ok else self.status_bar.show_error(msg)
        self._refresh_all()

    # --- Actions: lobbies ---

    def _on_create_lobby(self) -> None:
        dialog = NewLobbyDialog(self, controller=self.controller)
        self.wait_window(dialog)
        created = dialog.result
        self._refresh_all(selected=created.name if created else None)
        if created:
            self.status_bar.show_success(f"Lobby {created.name!r} created.")
            with contextlib.suppress(Exception):
                self.editor_panel.load_lobby(self.controller.get_lobby(created.name))

    def _on_lobby_selected(self, name: str) -> None:
        if not name:
            self.editor_panel.clear()
            self._refresh_hero_and_buttons()
            return
        try:
            lobby = self.controller.get_lobby(name)
        except Exception as exc:  # noqa: BLE001
            self.editor_panel.clear()
            self.status_bar.show_error(f"Could not load lobby: {exc}")
            return
        self.editor_panel.load_lobby(lobby)
        self.controller.settings.last_selected_lobby = name
        self._refresh_hero_and_buttons()

    def _on_edit_lobby(self, name: str) -> None:
        if not name:
            self.status_bar.show_warning("Select a lobby first, then click Edit.")
            return
        self._on_lobby_selected(name)
        self.editor_panel._name_entry.focus_set()  # noqa: SLF001

    def _on_apply_lobby_by_name(self, name: str) -> None:
        """Double-click on a lobby card: select it, load it, apply it."""
        try:
            lobby = self.controller.get_lobby(name)
        except Exception as exc:  # noqa: BLE001
            self.status_bar.show_error(f"Could not load lobby: {exc}")
            return
        self.editor_panel.load_lobby(lobby)
        self._apply_lobby(lobby, saved_name=name)

    def _on_apply_from_editor(self) -> None:
        if not self.editor_panel.get_original_name() and not self.list_panel.selected_name():
            self.status_bar.show_warning("Select a lobby first, or create a new one.")
            return
        lobby, error = self.editor_panel.validate_form()
        if lobby is None:
            self.status_bar.show_error(error or "Fix the form errors before applying.")
            return
        original = self.editor_panel.get_original_name()
        saved_name = original if original else lobby.name
        self._apply_lobby(lobby, saved_name=saved_name)

    def _apply_lobby(self, lobby: Lobby, *, saved_name: str) -> None:
        # Remember what was saved so we can warn about unsaved edits.
        differs = False
        try:
            saved = self.controller.get_lobby(saved_name)
            differs = (
                saved.passphrase != lobby.passphrase
                or saved.lobby_number != lobby.lobby_number
                or saved.name != lobby.name
                or saved.notes != lobby.notes
            )
        except Exception:  # noqa: BLE001
            differs = True
        ok, msg = self.controller.apply_lobby(lobby)
        if ok:
            if differs:
                msg += " Unsaved form changes were not stored — click Save Changes to keep them."
            self.status_bar.show_success(msg)
        else:
            self.status_bar.show_error(msg)
        self._refresh_all(
            selected=saved_name if saved_name in self.controller.list_lobby_names() else None
        )

    def _on_save_from_editor(self) -> None:
        lobby, error = self.editor_panel.validate_form()
        if lobby is None:
            self.status_bar.show_error(error or "Fix the form errors before saving.")
            return
        original = self.editor_panel.get_original_name()
        if not original:
            self.status_bar.show_warning("Select a lobby first.")
            return
        ok, msg = self.controller.update_lobby(
            original,
            lobby.passphrase,
            lobby.notes,
            lobby.lobby_number,
            new_name=lobby.name,
        )
        self.status_bar.show_success(msg) if ok else self.status_bar.show_error(msg)
        if ok:
            self._refresh_all(selected=lobby.name)

    def _on_delete_lobby(self, name: str) -> None:
        if not name:
            return
        if not messagebox.askyesno(
            "Delete Lobby",
            f"Move lobby {name!r} to the trash?\n\nYou can restore it from the Trash.",
            parent=self,
        ):
            return
        ok, msg, trash_path = self.controller.delete_lobby(name)
        if not ok:
            self.status_bar.show_error(msg)
            return
        self._refresh_all(selected="")
        if trash_path is not None:
            self.status_bar.show_undo(msg, lambda p=trash_path: self._undo_delete(p))
        else:
            self.status_bar.show_warning(msg)

    def _undo_delete(self, trash_path: Path) -> None:
        try:
            restored_name = self.controller.lobby_store.trash_original_name(trash_path)
        except Exception:  # noqa: BLE001
            restored_name = ""
        ok, msg = self.controller.undelete_lobby(trash_path)
        if ok:
            self.status_bar.show_success(msg)
            selected = (
                restored_name if restored_name in self.controller.list_lobby_names() else None
            )
            self._refresh_all(selected=selected)
        else:
            self.status_bar.show_error(msg)

    def _on_trash(self) -> None:
        dialog = TrashDialog(self, controller=self.controller)
        self.wait_window(dialog)
        if dialog.restored_any:
            self.status_bar.show_success("Restored lobby from trash.")
        self._refresh_all()

    def _on_go_public(self) -> None:
        if not messagebox.askyesno(
            "Go Public",
            "Remove the private-lobby files and restore your original game files?\n\n"
            "Restart RDR2 to play in the public session.",
            parent=self,
        ):
            return
        ok, msg = self.controller.go_public()
        self.status_bar.show_success(msg) if ok else self.status_bar.show_error(msg)
        self._refresh_all()

    def _on_clear_backup(self) -> None:
        if not messagebox.askyesno(
            "Clear Backup",
            "Delete the saved copy of your original game files?\n\n"
            "You will not be able to restore them automatically after this.",
            parent=self,
        ):
            return
        ok, msg = self.controller.clear_backup()
        self.status_bar.show_success(msg) if ok else self.status_bar.show_error(msg)
        self._refresh_all()

    def _on_extra_uniqueness(self, value: str) -> None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return
        _ok, msg = self.controller.set_extra_uniqueness(number)
        self.status_bar.show_info(msg)

    def _on_about(self) -> None:
        messagebox.showinfo(
            "About RDO Lobby Manager",
            f"RDO Lobby Manager v{APP_VERSION}\n\n"
            "Private-lobby manager for Red Dead Online.\n"
            "Rewritten from Faidh's original RDO Lobby Manager (Nexus mod 772).\n\n"
            "All lobby data is stored locally and encrypted at rest.",
            parent=self,
        )

    # --- Refresh / rendering ---

    def _refresh_all(self, *, selected: str | None = None, initial: bool = False) -> None:
        try:
            status = self.controller.get_status()
        except Exception as exc:  # noqa: BLE001
            status = {"rdr2_configured": False, "meta_state": "missing", "lobby_count": 0}
            self.status_bar.show_error(f"Could not read status: {exc}")

        current_selection = self.list_panel.selected_name()
        if selected is not None:
            desired = selected
        elif current_selection:
            desired = current_selection
        elif initial:
            desired = self.controller.settings.last_selected_lobby
        else:
            desired = ""

        self.list_panel.refresh(
            active_lobby=status.get("active_lobby") or "",
            selected=desired,
        )

        chosen = self.list_panel.selected_name()
        if chosen:
            try:
                lobby = self.controller.get_lobby(chosen)
                self.editor_panel.load_lobby(lobby)
            except Exception:  # noqa: BLE001
                self.editor_panel.clear()
        else:
            self.editor_panel.clear()

        self._update_hero(status)
        self._update_header(status)
        self._update_settings(status, chosen)

    def _refresh_hero_and_buttons(self) -> None:
        try:
            status = self.controller.get_status()
        except Exception:  # noqa: BLE001
            return
        self._update_hero(status)

    def _update_header(self, status: dict) -> None:
        if status.get("rdr2_running"):
            self._game_dot.configure(text_color=COLORS["warning"])
            self._game_pill_text.configure(text="RDR2 is running", text_color=COLORS["warning"])
        else:
            self._game_dot.configure(text_color=COLORS["text_dim"])
            self._game_pill_text.configure(text="Game closed", text_color=COLORS["text_muted"])

    def _update_hero(self, status: dict) -> None:
        state = status.get("meta_state", "missing")
        configured = bool(status.get("rdr2_configured"))
        path_valid = bool(status.get("rdr2_path_valid"))
        has_selection = bool(self.list_panel.selected_name())

        chips = [
            self._chip_pass,
            self._chip_number,
            self._chip_unique,
            self._chip_backup,
            self._pass_reveal_button,
            self._pass_copy_button,
        ]
        for chip in chips:
            chip.grid_remove()
        if state != "private" or not configured or not path_valid:
            # Forget the revealed passphrase whenever the card isn't showing a
            # private lobby, so the next one always starts masked.
            self._hero_passphrase = ""
            self._passphrase_visible = False

        backup_chip = "Backup saved" if status.get("has_snapshot") else "No backup yet"
        if not configured or not path_valid:
            self._hero_title.configure(text="RDR2 not found", text_color=COLORS["warning"])
            self._hero_desc.configure(
                text="We couldn't find a valid Red Dead Redemption 2 install. "
                "Use Auto-detect or Change Folder below to point the app at your game."
            )
            self._chip_backup.configure(text=backup_chip)
            self._chip_backup.grid()
        elif state == "private":
            active_name = status.get("active_lobby")
            passphrase = status.get("meta_passphrase") or ""
            number = status.get("meta_lobby_number", 1)
            unique = status.get("meta_extra_uniqueness", 0)
            title = f"Private lobby: {active_name}" if active_name else "Private lobby active"
            self._hero_title.configure(text=title, text_color=COLORS["accent"])
            self._hero_desc.configure(
                text="RDR2 will launch into this private lobby. Friends join automatically "
                "when they use the same passphrase and lobby number."
            )
            if passphrase != self._hero_passphrase:
                self._hero_passphrase = passphrase
                self._passphrase_visible = False
            self._render_passphrase_chip()
            self._chip_number.configure(text=f"Lobby #{number}")
            self._chip_unique.configure(text=f"Uniqueness {unique}")
            self._chip_backup.configure(text=backup_chip)
            for chip in chips:
                chip.grid()
        elif state == "incomplete":
            self._hero_title.configure(text="Lobby files incomplete", text_color=COLORS["warning"])
            self._hero_desc.configure(
                text="A custom startup.meta is present but no passphrase token could be read. "
                "Apply a lobby to rewrite the files, or click Go Public to restore your originals."
            )
            self._chip_backup.configure(text=backup_chip)
            self._chip_backup.grid()
        else:
            self._hero_title.configure(text="Public lobby", text_color=COLORS["success"])
            self._hero_desc.configure(
                text="Your game will launch into the normal public session. "
                "Pick a saved lobby and apply it to play privately."
            )
            self._chip_backup.configure(text=backup_chip)
            self._chip_backup.grid()

        can_apply = has_selection and configured and path_valid and not status.get("rdr2_running")
        self._apply_selected_button.configure(state="normal" if can_apply else "disabled")
        can_public = state in {"private", "incomplete"} and not status.get("rdr2_running")
        self._go_public_button.configure(state="normal" if can_public else "disabled")

    def _update_settings(self, status: dict, chosen: str) -> None:
        configured = bool(status.get("rdr2_configured"))
        path_valid = bool(status.get("rdr2_path_valid"))
        path = status.get("rdr2_path") or ""
        if configured:
            self._path_label.configure(
                text=path,
                text_color=COLORS["text"] if path_valid else COLORS["warning"],
            )
            self._path_note.configure(
                text="" if path_valid else "This folder does not look like a valid RDR2 install."
            )
        else:
            self._path_label.configure(
                text="No game folder selected yet.", text_color=COLORS["text_muted"]
            )
            self._path_note.configure(
                text="Choose your Red Dead Redemption 2 folder or use Auto-detect."
            )

        self._unique_var.set(str(status.get("extra_uniqueness", 0)))

        manifest = status.get("backup_manifest")
        if manifest:
            captured = str(manifest.get("captured_at", ""))[:16].replace("T", " ")
            meta_state = (
                "startup.meta existed"
                if manifest.get("startup_meta_existed")
                else "startup.meta was absent"
            )
            boot_state = (
                "boot file existed" if manifest.get("boot_flow_existed") else "boot file was absent"
            )
            self._backup_label.configure(
                text=f"Original files saved {captured} ({meta_state}; {boot_state})."
            )
        else:
            self._backup_label.configure(
                text="No backup yet — created automatically before your first apply."
            )
        can_clear = bool(manifest) and status.get("meta_state") not in {"private", "incomplete"}
        self._clear_backup_button.configure(state="normal" if can_clear else "disabled")

        has_selection = bool(chosen)
        can_apply = has_selection and configured and path_valid and not status.get("rdr2_running")
        self._apply_selected_button.configure(state="normal" if can_apply else "disabled")

    # --- Shutdown ---

    def _on_close(self) -> None:
        with contextlib.suppress(Exception):
            w = self.winfo_width()
            h = self.winfo_height()
            if w > 100 and h > 100:
                self.controller.settings.window_width = w
                self.controller.settings.window_height = h
        with contextlib.suppress(Exception):
            self.controller.save_settings()
        self.destroy()
