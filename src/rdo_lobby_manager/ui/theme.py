"""Shared colours and fonts for the CustomTkinter UI (dark, amber accent)."""

from __future__ import annotations

import customtkinter as ctk

FONT_FAMILY = "Segoe UI"

COLORS: dict[str, str] = {
    "bg": "#0d0f13",
    "sidebar": "#12151b",
    "surface": "#171b23",
    "surface_alt": "#1e2430",
    "surface_hover": "#252c3a",
    "border": "#2a3140",
    "text": "#f1f3f7",
    "text_muted": "#8d96a8",
    "text_dim": "#5c6577",
    "accent": "#e0a458",
    "accent_hover": "#eeb870",
    "accent_text": "#1a1409",
    "success": "#4ade80",
    "success_bg": "#12261b",
    "warning": "#fbbf24",
    "warning_bg": "#2a2110",
    "danger": "#f87171",
    "danger_hover": "#fca5a5",
    "danger_bg": "#2a1414",
    "info": "#60a5fa",
    "info_bg": "#111d2e",
    "pill": "#222936",
}


def font(size: int = 13, weight: str = "normal") -> ctk.CTkFont:
    """Return a CTkFont using the app font family."""
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight=weight)
