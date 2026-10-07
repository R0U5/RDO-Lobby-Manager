# Branded assets generator for RDO Lobby Manager installer
#
# This script generates the installer assets (icon and wizard images) from code.
# The assets are build inputs, not committed binaries (or committed if generation
# is non-deterministic — state which and why). The build script + CI must generate
# them before iscc runs.
#
# If Pillow cannot be added offline/cleanly, fall back to committing minimal
# generated BMPs and .ico produced once, with the generator kept for reproducibility.

import sys
from pathlib import Path
from typing import Tuple

try:
    from PIL import Image, ImageDraw, ImageFont
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False
    print("Warning: Pillow not available, using fallback assets")

def create_app_icon(output_path: Path):
    """Create app.ico with multiple sizes for Windows"""
    if not PILLOW_AVAILABLE:
        create_fallback_app_icon(output_path)
        return
    
    # Create a 256x256 image with cyan accent on dark background
    size = 256
    img = Image.new('RGBA', (size, size), (10, 13, 20, 255))  # Dark background
    draw = ImageDraw.Draw(img)
    
    # Draw a simple RDO Lobby Manager icon
    # Main icon: a stylized "R" in cyan
    cyan = (34, 211, 238, 255)  # Cyan accent
    
    # Draw a simple "R" shape
    center = size // 2
    radius = size * 0.4
    
    # Draw the arc for the "R"
    draw.ellipse([center - radius, center - radius, center + radius, center + radius], 
                 outline=cyan, width=size // 8)
    
    # Draw the vertical line for the "R"
    line_width = size // 10
    draw.rectangle([center - radius * 0.6, center - radius * 0.8, 
                    center - radius * 0.2, center + radius * 0.8], 
                   fill=cyan)
    
    # Save as ICO with multiple sizes
    img.save(output_path, 'ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Generated app.ico at {output_path}")

def create_fallback_app_icon(output_path: Path):
    """Create a simple fallback app.ico (1x1 pixel)"""
    # Create a simple 1x1 pixel black icon
    with open(output_path, 'wb') as f:
        # ICO file header
        f.write(b'II')  # Windows icon signature
        f.write(b'\x00\x00')  # Reserved
        f.write(b'\x01\x00')  # Number of images
        f.write(b'\x00\x00')  # Reserved
        f.write(b'\x01\x00')  # Image width (1)
        f.write(b'\x01\x00')  # Image height (1)
        f.write(b'\x00\x01')  # Number of colors (2)
        f.write(b'\x00\x00')  # Reserved
        f.write(b'\x02\x00')  # Size of pixel data
        f.write(b'\x00\x00\x00\x00')  # Offset to pixel data
        
        # Pixel data (1 black pixel)
        f.write(b'\x00\x00\x00\x00')  # Black pixel
    
    print(f"Generated fallback app.ico at {output_path}")

def create_wizard_bmp(output_path: Path):
    """Create wizard.bmp for the modern wizard style"""
    if not PILLOW_AVAILABLE:
        create_fallback_wizard_bmp(output_path)
        return
    
    # Create a 620x420 image (typical wizard size)
    width, height = 620, 420
    img = Image.new('RGB', (width, height), (10, 13, 20))  # Dark background
    draw = ImageDraw.Draw(img)
    
    # Draw a gradient-like effect with cyan accent
    cyan = (34, 211, 238)  # Cyan accent
    
    # Draw a header bar
    draw.rectangle([0, 0, width, 80], fill=(15, 20, 32))  # Darker header
    
    # Draw the title
    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except:
        font = ImageFont.load_default()
    
    draw.text((width // 2 - 200, 20), "RDO Lobby Manager", 
              fill=cyan, font=font)
    
    # Draw a simple illustration
    # Draw a stylized RDR2-like silhouette
    rdr2_color = (232, 236, 244)  # Light text color
    
    # Draw a simple tree silhouette
    for y in range(100, 300):
        tree_width = 60 + (y - 100) % 40
        draw.rectangle([width // 2 - tree_width // 2, y, 
                       width // 2 + tree_width // 2, y + 20], 
                      fill=rdr2_color)
    
    # Draw a simple house
    house_x = width // 2 - 100
    house_y = 250
    draw.rectangle([house_x, house_y, house_x + 200, house_y + 100], 
                   fill=rdr2_color)
    draw.polygon([house_x + 100, house_y, house_x + 50, house_y + 80, 
                  house_x + 150, house_y + 80], fill=rdr2_color)
    
    # Save as BMP
    img.save(output_path, 'BMP')
    print(f"Generated wizard.bmp at {output_path}")

def create_fallback_wizard_bmp(output_path: Path):
    """Create a simple fallback wizard.bmp (1x1 pixel)"""
    # Create a simple 1x1 pixel black BMP
    with open(output_path, 'wb') as f:
        # BMP file header
        f.write(b'BM')  # BMP signature
        f.write(b'\x0E\x00\x00\x00')  # File size (14 bytes)
        f.write(b'\x00\x00\x00\x00')  # Reserved
        f.write(b'\x0E\x00\x00\x00')  # Offset to pixel data
        
        # DIB header
        f.write(b'\x28\x00\x00\x00')  # DIB header size (40 bytes)
        f.write(b'\x01\x00\x00\x00')  # Width (1)
        f.write(b'\x01\x00\x00\x00')  # Height (1)
        f.write(b'\x01\x00')  # Number of planes
        f.write(b'\x01\x00')  # Bits per pixel
        f.write(b'\x00\x00\x00\x00')  # Compression
        f.write(b'\x00\x00\x00\x00')  # Image size
        f.write(b'\x00\x00\x00\x00')  # X pixels per meter
        f.write(b'\x00\x00\x00\x00')  # Y pixels per meter
        f.write(b'\x00\x00\x00\x00')  # Colors used
        f.write(b'\x00\x00\x00\x00')  # Important colors
        
        # Pixel data (1 black pixel)
        f.write(b'\x00\x00\x00')
    
    print(f"Generated fallback wizard.bmp at {output_path}")

def create_wizard_small_bmp(output_path: Path):
    """Create wizard-small.bmp for the small wizard image"""
    if not PILLOW_AVAILABLE:
        create_fallback_wizard_small_bmp(output_path)
        return
    
    # Create a 164x124 image (typical small wizard size)
    width, height = 164, 124
    img = Image.new('RGB', (width, height), (10, 13, 20))  # Dark background
    draw = ImageDraw.Draw(img)
    
    # Draw a simple icon
    cyan = (34, 211, 238)  # Cyan accent
    
    # Draw a simple "R" in the center
    center_x, center_y = width // 2, height // 2
    radius = min(width, height) * 0.3
    
    # Draw the arc for the "R"
    draw.ellipse([center_x - radius, center_y - radius, 
                  center_x + radius, center_y + radius], 
                 outline=cyan, width=max(1, width // 10))
    
    # Draw the vertical line for the "R"
    line_width = max(1, width // 10)
    draw.rectangle([center_x - radius * 0.6, center_y - radius * 0.8, 
                    center_x - radius * 0.2, center_y + radius * 0.8], 
                   fill=cyan)
    
    # Save as BMP
    img.save(output_path, 'BMP')
    print(f"Generated wizard-small.bmp at {output_path}")

def create_fallback_wizard_small_bmp(output_path: Path):
    """Create a simple fallback wizard-small.bmp (1x1 pixel)"""
    # Create a simple 1x1 pixel black BMP
    with open(output_path, 'wb') as f:
        # BMP file header
        f.write(b'BM')  # BMP signature
        f.write(b'\x0E\x00\x00\x00')  # File size (14 bytes)
        f.write(b'\x00\x00\x00\x00')  # Reserved
        f.write(b'\x0E\x00\x00\x00')  # Offset to pixel data
        
        # DIB header
        f.write(b'\x28\x00\x00\x00')  # DIB header size (40 bytes)
        f.write(b'\x01\x00\x00\x00')  # Width (1)
        f.write(b'\x01\x00\x00\x00')  # Height (1)
        f.write(b'\x01\x00')  # Number of planes
        f.write(b'\x01\x00')  # Bits per pixel
        f.write(b'\x00\x00\x00\x00')  # Compression
        f.write(b'\x00\x00\x00\x00')  # Image size
        f.write(b'\x00\x00\x00\x00')  # X pixels per meter
        f.write(b'\x00\x00\x00\x00')  # Y pixels per meter
        f.write(b'\x00\x00\x00\x00')  # Colors used
        f.write(b'\x00\x00\x00\x00')  # Important colors
        
        # Pixel data (1 black pixel)
        f.write(b'\x00\x00\x00')
    
    print(f"Generated fallback wizard-small.bmp at {output_path}")

def main():
    """Main function to generate all assets"""
    assets_dir = Path(__file__).parent / 'assets'
    assets_dir.mkdir(exist_ok=True)
    
    print("Generating RDO Lobby Manager installer assets...")
    
    # Generate app.ico
    app_icon_path = assets_dir / 'app.ico'
    create_app_icon(app_icon_path)
    
    # Generate wizard.bmp
    wizard_bmp_path = assets_dir / 'wizard.bmp'
    create_wizard_bmp(wizard_bmp_path)
    
    # Generate wizard-small.bmp
    wizard_small_bmp_path = assets_dir / 'wizard-small.bmp'
    create_wizard_small_bmp(wizard_small_bmp_path)
    
    print("All assets generated successfully!")

if __name__ == '__main__':
    main()