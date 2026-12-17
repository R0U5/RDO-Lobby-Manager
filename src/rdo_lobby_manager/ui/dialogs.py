"""Modal dialogs: New Lobby, Trash browser and install picker."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from tkinter import StringVar

import customtkinter as ctk

from rdo_lobby_manager.app import AppController
from rdo_lobby_manager.domain.install_detect import InstallCandidate
from rdo_lobby_manager.domain.lobby import Lobby
from rdo_lobby_manager.ui.theme import COLORS, font


class _BaseDialog(ctk.CTkToplevel):
    """Small helper for styled modal dialogs."""

    def __init__(self, master: ctk.CTk, *, title: str, geometry: str) -> None:
        super().__init__(master)
        self.title(title)
        self.geometry(geometry)
        self.resizable(False, False)
        self.configure(fg_color=COLORS["bg"])
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.transient(master)
        self.after(80, self._make_modal)

    def _make_modal(self) -> None:
        with contextlib.suppress(Exception):
            self.grab_set()
            self.lift()
            self.focus_force()

    def _on_cancel(self) -> None:
        self._close()

    def _close(self) -> None:
        with contextlib.suppress(Exception):
            self.grab_release()
        self.destroy()


class NewLobbyDialog(_BaseDialog):
    """Modal dialog for creating a new saved lobby.

    After ``wait_window(dialog)``, ``dialog.result`` is the created Lobby or
    None if the dialog was cancelled.
    """

    def __init__(
        self,
        master: ctk.CTk,
        *,
        controller: AppController,
    ) -> None:
        super().__init__(master, title="New Lobby", geometry="500x540")
        self.minsize(460, 520)
        self._controller = controller
        self.result: Lobby | None = None

        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=24, pady=(22, 8), sticky="ew")
        ctk.CTkLabel(
            header,
            text="Create a new lobby",
            font=font(20, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text="Save a passphrase here, then apply it whenever you want to play privately.",
            font=font(12),
            text_color=COLORS["text_muted"],
            anchor="w",
            justify="left",
            wraplength=440,
        ).grid(row=1, column=0, pady=(4, 0), sticky="w")

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.grid(row=1, column=0, padx=24, pady=(8, 0), sticky="ew")
        form.grid_columnconfigure(0, weight=1)
        form.grid_columnconfigure(1, weight=0)

        self._label(form, "NAME", 0, 0)
        self._name_var = StringVar(value="")
        self._name_entry = self._entry(
            form, textvariable=self._name_var, placeholder_text="e.g. Friday Night Posse"
        )
        self._name_entry.grid(row=1, column=0, columnspan=2, pady=(0, 12), sticky="ew")

        self._label(form, "PASSPHRASE", 2, 0)
        self._label(form, "LOBBY NUMBER", 2, 1)

        pass_row = ctk.CTkFrame(form, fg_color="transparent")
        pass_row.grid(row=3, column=0, padx=(0, 10), pady=(0, 12), sticky="ew")
        pass_row.grid_columnconfigure(0, weight=1)
        self._pass_var = StringVar(value="")
        self._pass_entry = self._entry(
            pass_row,
            textvariable=self._pass_var,
            placeholder_text="Shared secret code",
            show="â€¢",
        )
        self._pass_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self._show_pass = False
        self._show_button = ctk.CTkButton(
            pass_row,
            text="Show",
            width=64,
            height=36,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._toggle_pass,
        )
        self._show_button.grid(row=0, column=1, sticky="e")

        self._number_var = StringVar(value="1")
        self._number_menu = ctk.CTkOptionMenu(
            form,
            values=[str(i) for i in range(1, 33)],
            variable=self._number_var,
            width=110,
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
        self._number_menu.grid(row=3, column=1, pady=(0, 12), sticky="ew")

        self._label(form, "NOTES (OPTIONAL, STORED ON THIS PC ONLY)", 4, 0)
        self._notes_text = ctk.CTkTextbox(
            form,
            height=86,
            corner_radius=8,
            font=font(12),
            fg_color=COLORS["bg"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            wrap="word",
        )
        self._notes_text.grid(row=5, column=0, columnspan=2, pady=(0, 8), sticky="ew")

        hint = ctk.CTkLabel(
            form,
            text="Share both the passphrase and the lobby number with friends â€” they must match exactly.",
            font=font(11),
            text_color=COLORS["text_dim"],
            anchor="w",
            justify="left",
            wraplength=440,
        )
        hint.grid(row=6, column=0, columnspan=2, sticky="w")

        self._error_label = ctk.CTkLabel(
            self,
            text="",
            font=font(12),
            text_color=COLORS["danger"],
            wraplength=440,
            justify="left",
            anchor="w",
        )
        self._error_label.grid(row=2, column=0, padx=24, pady=(10, 0), sticky="ew")

        button_row = ctk.CTkFrame(self, fg_color="transparent")
        button_row.grid(row=3, column=0, padx=24, pady=(16, 22), sticky="sew")
        button_row.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            button_row,
            text="Cancel",
            width=110,
            height=38,
            corner_radius=10,
            font=font(13),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_cancel,
        ).grid(row=0, column=1, padx=(0, 8), sticky="e")

        ctk.CTkButton(
            button_row,
            text="Create Lobby",
            width=150,
            height=38,
            corner_radius=10,
            font=font(13, "bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=self._on_create,
        ).grid(row=0, column=2, sticky="e")

        self._name_entry.bind("<Return>", lambda _e: self._on_create())
        self._pass_entry.bind("<Return>", lambda _e: self._on_create())

    @staticmethod
    def _label(parent: ctk.CTkFrame, text: str, row: int, col: int) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            font=font(11, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=row, column=col, padx=(0, 10), pady=(0, 4), sticky="w")

    @staticmethod
    def _entry(parent: ctk.CTkFrame, **kwargs: object) -> ctk.CTkEntry:
        return ctk.CTkEntry(
            parent,
            height=36,
            corner_radius=8,
            font=font(13),
            fg_color=COLORS["bg"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            **kwargs,  # type: ignore[arg-type]
        )

    def _toggle_pass(self) -> None:
        self._show_pass = not self._show_pass
        self._pass_entry.configure(show="" if self._show_pass else "â€¢")
        self._show_button.configure(text="Hide" if self._show_pass else "Show")

    def _on_create(self) -> None:
        name = self._name_var.get()
        passphrase = self._pass_var.get()
        notes = self._notes_text.get("1.0", "end-1c")
        try:
            number = int(self._number_var.get())
        except (TypeError, ValueError):
            number = 0
        try:
            lobby = Lobby(name=name, passphrase=passphrase, notes=notes, lobby_number=number)
        except Exception as exc:  # noqa: BLE001  -- inline validation
            self._show_error(str(exc))
            return

        ok, msg = self._controller.create_lobby(
            name=lobby.name,
            passphrase=lobby.passphrase,
            notes=lobby.notes,
            lobby_number=lobby.lobby_number,
        )
        if not ok:
            self._show_error(msg)
            return

        self.result = lobby
        self._close()

    def _show_error(self, msg: str) -> None:
        self._error_label.configure(text=msg)


class TrashDialog(_BaseDialog):
    """Lists deleted lobbies from the trash folder and lets the user restore them."""

    def __init__(self, master: ctk.CTk, *, controller: AppController) -> None:
        super().__init__(master, title="Trash", geometry="560x460")
        self.minsize(500, 380)
        self._controller = controller
        self.restored_any = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=24, pady=(20, 8), sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="Trash",
            font=font(20, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text="Deleted lobbies stay here until you restore them.",
            font=font(12),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w")

        self._list = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["sidebar"],
            corner_radius=12,
            scrollbar_button_color=COLORS["surface_hover"],
        )
        self._list.grid(row=1, column=0, padx=20, pady=8, sticky="nsew")
        self._list.grid_columnconfigure(0, weight=1)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, padx=24, pady=(10, 20), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(
            footer,
            text="Close",
            width=110,
            height=36,
            corner_radius=10,
            font=font(13),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_cancel,
        ).grid(row=0, column=1, sticky="e")

        self._render()

    def _render(self) -> None:
        for child in self._list.winfo_children():
            child.destroy()
        entries = self._controller.list_trash()
        if not entries:
            ctk.CTkLabel(
                self._list,
                text="Trash is empty.",
                font=font(12),
                text_color=COLORS["text_muted"],
            ).grid(row=0, column=0, padx=12, pady=28)
            return
        for index, (path, name) in enumerate(entries):
            row = ctk.CTkFrame(
                self._list,
                fg_color=COLORS["surface"],
                corner_radius=10,
                border_width=1,
                border_color=COLORS["border"],
            )
            row.grid(row=index, column=0, padx=2, pady=4, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(
                row,
                text=name,
                font=font(13, "bold"),
                text_color=COLORS["text"],
                anchor="w",
            ).grid(row=0, column=0, padx=12, pady=(8, 0), sticky="w")
            ctk.CTkLabel(
                row,
                text=f"Deleted {self._format_time(path)}",
                font=font(11),
                text_color=COLORS["text_muted"],
                anchor="w",
            ).grid(row=1, column=0, padx=12, pady=(0, 8), sticky="w")
            ctk.CTkButton(
                row,
                text="Restore",
                width=86,
                height=30,
                corner_radius=8,
                font=font(12, "bold"),
                fg_color=COLORS["accent"],
                hover_color=COLORS["accent_hover"],
                text_color=COLORS["accent_text"],
                command=lambda p=path: self._restore(p),
            ).grid(row=0, column=1, rowspan=2, padx=12, pady=10, sticky="e")

    @staticmethod
    def _format_time(path: Path) -> str:
        try:
            mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).astimezone()
            return mtime.strftime("%Y-%m-%d %H:%M")
        except OSError:
            return "unknown"

    def _restore(self, path: Path) -> None:
        self._controller.undelete_lobby(path)
        self.restored_any = True
        self._render()


class InstallPickerDialog(_BaseDialog):
    """Lets the user pick between multiple detected RDR2 installs."""

    def __init__(
        self,
        master: ctk.CTk,
        *,
        candidates: list[InstallCandidate],
    ) -> None:
        super().__init__(master, title="Choose RDR2 Install", geometry="600x420")
        self.minsize(540, 360)
        self.result: Path | None = None
        self._candidates = candidates
        self._selection = StringVar(value=str(candidates[0].path) if candidates else "")

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            self,
            text="Multiple RDR2 installs found",
            font=font(18, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=0, padx=24, pady=(20, 4), sticky="w")

        listing = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["sidebar"],
            corner_radius=12,
            scrollbar_button_color=COLORS["surface_hover"],
        )
        listing.grid(row=1, column=0, padx=20, pady=8, sticky="nsew")
        listing.grid_columnconfigure(0, weight=1)

        for index, candidate in enumerate(candidates):
            row = ctk.CTkFrame(
                listing,
                fg_color=COLORS["surface"],
                corner_radius=10,
                border_width=1,
                border_color=COLORS["border"],
            )
            row.grid(row=index, column=0, padx=2, pady=4, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkRadioButton(
                row,
                text=f"{candidate.source}",
                variable=self._selection,
                value=str(candidate.path),
                font=font(12, "bold"),
                text_color=COLORS["text"],
                fg_color=COLORS["accent"],
                hover_color=COLORS["accent_hover"],
                border_color=COLORS["text_dim"],
            ).grid(row=0, column=0, padx=12, pady=(10, 0), sticky="w")
            ctk.CTkLabel(
                row,
                text=str(candidate.path),
                font=font(11),
                text_color=COLORS["text_muted"],
                anchor="w",
                justify="left",
                wraplength=480,
            ).grid(row=1, column=0, padx=(38, 12), pady=(0, 10), sticky="w")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, padx=24, pady=(10, 20), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(
            footer,
            text="Cancel",
            width=100,
            height=36,
            corner_radius=10,
            font=font(13),
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text"],
            command=self._on_cancel,
        ).grid(row=0, column=1, padx=(0, 8), sticky="e")
        ctk.CTkButton(
            footer,
            text="Use This Install",
            width=150,
            height=36,
            corner_radius=10,
            font=font(13, "bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=self._on_pick,
        ).grid(row=0, column=2, sticky="e")

    def _on_pick(self) -> None:
        value = self._selection.get()
        self.result = Path(value) if value else None
        self._close()
