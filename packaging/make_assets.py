"""Branded asset generator for the RDO Lobby Manager installer.

Generates the icon and wizard images from code so the build has deterministic
inputs. Pillow is required; if it is missing the script fails loudly rather
than writing a corrupt ICO/BMP that would only surface at install time.
"""

from __future__ import annotations

from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover - exercised only without Pillow
    raise SystemExit(
        "Pillow is required to generate installer assets. "
        "Install it with: python -m pip install Pillow"
    ) from exc


def create_app_icon(output_path: Path) -> None:
    """Create app.ico with multiple sizes for Windows."""
    size = 256
    img = Image.new("RGBA", (size, size), (10, 13, 20, 255))
    draw = ImageDraw.Draw(img)

    cyan = (34, 211, 238, 255)
    center = size // 2
    radius = size * 0.4

    draw.ellipse(
        [center - radius, center - radius, center + radius, center + radius],
        outline=cyan,
        width=size // 8,
    )
    draw.rectangle(
        [
            center - radius * 0.6,
            center - radius * 0.8,
            center - radius * 0.2,
            center + radius * 0.8,
        ],
        fill=cyan,
    )

    img.save(
        output_path,
        "ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated app.ico at {output_path}")


def create_wizard_bmp(output_path: Path) -> None:
    """Create wizard.bmp for the modern wizard style."""
    width, height = 620, 420
    img = Image.new("RGB", (width, height), (10, 13, 20))
    draw = ImageDraw.Draw(img)

    cyan = (34, 211, 238)
    draw.rectangle([0, 0, width, 80], fill=(15, 20, 32))

    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except OSError:
        font = ImageFont.load_default()

    draw.text((width // 2 - 200, 20), "RDO Lobby Manager", fill=cyan, font=font)

    rdr2_color = (232, 236, 244)
    for y in range(100, 300):
        tree_width = 60 + (y - 100) % 40
        draw.rectangle(
            [width // 2 - tree_width // 2, y, width // 2 + tree_width // 2, y + 20],
            fill=rdr2_color,
        )

    house_x = width // 2 - 100
    house_y = 250
    draw.rectangle([house_x, house_y, house_x + 200, house_y + 100], fill=rdr2_color)
    draw.polygon(
        [house_x + 100, house_y, house_x + 50, house_y + 80, house_x + 150, house_y + 80],
        fill=rdr2_color,
    )

    img.save(output_path, "BMP")
    print(f"Generated wizard.bmp at {output_path}")


def create_wizard_small_bmp(output_path: Path) -> None:
    """Create wizard-small.bmp for the small wizard image."""
    width, height = 164, 124
    img = Image.new("RGB", (width, height), (10, 13, 20))
    draw = ImageDraw.Draw(img)

    cyan = (34, 211, 238)
    center_x, center_y = width // 2, height // 2
    radius = min(width, height) * 0.3

    draw.ellipse(
        [center_x - radius, center_y - radius, center_x + radius, center_y + radius],
        outline=cyan,
        width=max(1, width // 10),
    )
    draw.rectangle(
        [
            center_x - radius * 0.6,
            center_y - radius * 0.8,
            center_x - radius * 0.2,
            center_y + radius * 0.8,
        ],
        fill=cyan,
    )

    img.save(output_path, "BMP")
    print(f"Generated wizard-small.bmp at {output_path}")


def main() -> None:
    """Generate all installer assets."""
    assets_dir = Path(__file__).parent / "assets"
    assets_dir.mkdir(exist_ok=True)

    print("Generating RDO Lobby Manager installer assets...")
    create_app_icon(assets_dir / "app.ico")
    create_wizard_bmp(assets_dir / "wizard.bmp")
    create_wizard_small_bmp(assets_dir / "wizard-small.bmp")
    print("All assets generated successfully!")


if __name__ == "__main__":
    main()
