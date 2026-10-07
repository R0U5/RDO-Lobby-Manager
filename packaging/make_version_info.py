# PyInstaller version resource generator for RDO Lobby Manager
#
# This script generates version_info.txt for PyInstaller from the app's version.
# The version is read from rdo_lobby_manager.__version__ or can be overridden
# via the /DMyAppVersion parameter from Inno Setup.

import sys
from pathlib import Path

def get_version_from_init():
    """Get version from rdo_lobby_manager.__version__"""
    try:
        # Add src to path to import rdo_lobby_manager
        sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))
        from rdo_lobby_manager import __version__
        return __version__
    except ImportError:
        print("Error: Could not import rdo_lobby_manager")
        sys.exit(1)

def get_version_from_env():
    """Get version from environment variable (for CI/CD)"""
    return sys.argv[1] if len(sys.argv) > 1 else None

def generate_version_info(version):
    """Generate version_info.txt content for PyInstaller"""
    # PyInstaller expects a specific format for version resources
    # This is a simplified version_info.txt that PyInstaller can use
    content = f'''[Metadata]
Version = {version}
CompanyName = R0U5
FileVersion = {version}
ProductVersion = {version}
InternalName = RdoLobbyManager
OriginalFilename = RdoLobbyManager.exe
Description = RDO Lobby Manager
LegalCopyright = MIT
'''
    return content

def main():
    # Try to get version from environment first (for CI/CD)
    version = get_version_from_env()
    
    if not version:
        # Fall back to reading from the package
        version = get_version_from_init()
    
    print(f"Generating version_info.txt with version: {version}")
    
    # Generate version_info.txt content
    version_info_content = generate_version_info(version)
    
    # Write to file
    output_path = Path(__file__).parent / 'version_info.txt'
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(version_info_content)
    
    print(f"Generated version_info.txt at {output_path}")

if __name__ == '__main__':
    main()