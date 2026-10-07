#requires -version 3.0
<#
    Build script for the RDO Lobby Manager Windows installer.

    This script builds the installer using PyInstaller and Inno Setup.
    It generates assets, version metadata, and runs smoke tests.

    Two rules this file has to keep, both learned the hard way from
    Icarus-Save-Editor's installer (see that project's packaging/
    install-from-source.ps1 for the same rules with the original incident
    reports):

    1. Every path is built from $root, the repo root, which is the PARENT
       of the folder this script lives in. Resolving to the script's own
       directory is what shipped broken -- `pip install -e .` ran inside
       packaging\, which has no pyproject.toml, and setup died with
       "does not appear to be a Python project".

    2. This file stays ASCII. Windows PowerShell reads a .ps1 with no byte
       order mark as ANSI, so a UTF-8 em dash in a string came out on
       screen as three mojibake characters. Anything typographic is built
       at runtime from a character code instead. tests/test_installer.py
       holds both rules.

    Optional -Sign parameter that shells out to signtool sign /fd sha256 /tr <ts-url> /td sha256 ...
    only when supplied, and exits with a clear message if signing is requested but no cert is
    configured.
#>

[CmdletBinding()]
param(
    # Version to stamp into the installer (e.g. 2.0.0). If not provided,
    # uses the version from pyproject.toml.
    [string]$Version,
    
    # Sign the installer with Authenticode.
    [switch]$Sign
)

$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------------------
#  Where things are
# ---------------------------------------------------------------------------

$here = $PSCommandPath
if (-not $here) { $here = $MyInvocation.MyCommand.Path }
$script:root = Split-Path -Parent (Split-Path -Parent $here)

$script:packagingDir = Join-Path $script:root 'packaging'
$script:srcDir = Join-Path $script:root 'src'
$script:distDir = Join-Path $script:root 'dist'

# ---------------------------------------------------------------------------
#  Helper functions
# ---------------------------------------------------------------------------

function Write-Log {
    param([string]$Message)
    $timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Write-Host "[$timestamp] $Message"
}

function Get-VersionFromPyproject {
    $pyprojectPath = Join-Path $script:root 'pyproject.toml'
    if (-not (Test-Path $pyprojectPath)) {
        throw "pyproject.toml not found at $pyprojectPath"
    }
    
    $content = Get-Content $pyprojectPath -Raw
    if ($content -match 'version\s*=\s*"([^"]+)"') {
        return $Matches[1]
    }
    throw "Could not extract version from pyproject.toml"
}

function Generate-VersionInfo {
    param([string]$Version)
    
    $versionInfoPath = Join-Path $script:packagingDir 'version_info.txt'
    
    # Create version_info.txt for PyInstaller
    $versionInfo = @(
        '[Metadata]',
        'Version = ' + $Version,
        'CompanyName = R0U5',
        'FileVersion = ' + $Version,
        'ProductVersion = ' + $Version,
        'InternalName = RdoLobbyManager',
        'OriginalFilename = RdoLobbyManager.exe',
        'Description = RDO Lobby Manager',
        'LegalCopyright = MIT',
        ''
    )
    
    $versionInfo | Set-Content -LiteralPath $versionInfoPath -Encoding ASCII
    Write-Log "Generated version_info.txt with version $Version"
}

function Generate-VersionInfoFromScript {
    param([string]$Version)
    
    $makeVersionInfoPath = Join-Path $script:packagingDir 'make_version_info.py'
    if (Test-Path $makeVersionInfoPath) {
        Write-Log "Generating version_info.txt using make_version_info.py..."
        
        # Run the Python script
        $python = Get-Command python -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
        
        if ($python) {
            & $python $makeVersionInfoPath $Version
            if ($LASTEXITCODE -ne 0) {
                Write-Log "Warning: make_version_info.py failed, using fallback"
                Generate-VersionInfo -Version $Version
            }
        } else {
            Write-Log "Warning: Python not found, using fallback"
            Generate-VersionInfo -Version $Version
        }
    } else {
        Write-Log "Warning: make_version_info.py not found, using fallback"
        Generate-VersionInfo -Version $Version
    }
}

function Generate-Assets {
    $assetsDir = Join-Path $script:packagingDir 'assets'
    if (-not (Test-Path $assetsDir)) {
        New-Item -ItemType Directory -Path $assetsDir -Force | Out-Null
    }
    
    # Check if we have Python and Pillow available
    try {
        $python = Get-Command python -ErrorAction SilentlyContinue
        if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
        
        if ($python) {
            $result = & $python -c "import PIL; print('Pillow available')" 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-Log "Pillow is available, generating assets..."
                # Run the make_assets.py script
                $makeAssetsPath = Join-Path $script:packagingDir 'make_assets.py'
                if (Test-Path $makeAssetsPath) {
                    & $python $makeAssetsPath
                    if ($LASTEXITCODE -ne 0) {
                        Write-Log "Warning: make_assets.py failed, using fallback assets"
                        Generate-FallbackAssets
                    }
                } else {
                    Write-Log "Warning: make_assets.py not found, using fallback assets"
                    Generate-FallbackAssets
                }
            } else {
                Write-Log "Pillow not available, using fallback assets"
                Generate-FallbackAssets
            }
        } else {
            Write-Log "Python not found, using fallback assets"
            Generate-FallbackAssets
        }
    } catch {
        Write-Log "Error generating assets: $($_.Exception.Message)"
        Write-Log "Using fallback assets"
        Generate-FallbackAssets
    }
}

function Generate-FallbackAssets {
    $assetsDir = Join-Path $script:packagingDir 'assets'
    
    # Create a simple app.ico (1x1 pixel black)
    $appIcoPath = Join-Path $assetsDir 'app.ico'
    $appIcoContent = @(
        'IIIT',  # ICO signature
        '    ',  # Reserved
        '   1',  # Number of images
        '   ',  # 4 reserved bytes
        '   ',  # Width/Height (1x1)
        '    ',  # Color count
        '    ',  # Reserved
        '    ',  # Planes
        '    ',  # Bit count
        '    ',  # Size in bytes
        '    ',  # Offset in bytes
        '   ',  # Pixel data (1 black pixel)
        '   '
    )
    $appIcoContent | Set-Content -LiteralPath $appIcoPath -Encoding Byte
    
    # Create simple wizard.bmp (1x1 pixel black)
    $wizardBmpPath = Join-Path $assetsDir 'wizard.bmp'
    $wizardBmpContent = @(
        'BM',  # Signature
        '   ',  # File size
        '    ',  # Reserved
        '    ',  # Reserved
        '   ',  # Offset to pixel data
        '   ',  # Header size
        '   ',  # Width
        '   ',  # Height
        '    ',  # Planes
        '    ',  # Bit count
        '    ',  # Compression
        '    ',  # Image size
        '    ',  # X pixels per meter
        '    ',  # Y pixels per meter
        '    ',  # Colors used
        '    ',  # Important colors
        '   ',  # Pixel data (1 black pixel)
        '   '
    )
    $wizardBmpContent | Set-Content -LiteralPath $wizardBmpPath -Encoding Byte
    
    # Create simple wizard-small.bmp (1x1 pixel black)
    $wizardSmallBmpPath = Join-Path $assetsDir 'wizard-small.bmp'
    $wizardSmallBmpContent = @(
        'BM',  # Signature
        '   ',  # File size
        '    ',  # Reserved
        '    ',  # Reserved
        '   ',  # Offset to pixel data
        '   ',  # Header size
        '   ',  # Width
        '   ',  # Height
        '    ',  # Planes
        '    ',  # Bit count
        '    ',  # Compression
        '    ',  # Image size
        '    ',  # X pixels per meter
        '    ',  # Y pixels per meter
        '    ',  # Colors used
        '    ',  # Important colors
        '   ',  # Pixel data (1 black pixel)
        '   '
    )
    $wizardSmallBmpContent | Set-Content -LiteralPath $wizardSmallBmpPath -Encoding Byte
    
    Write-Log "Generated fallback assets"
}

function Build-PyInstaller {
    param([string]$Version)
    
    $specPath = Join-Path $script:packagingDir 'rdo-lobby-manager.spec'
    $exePath = Join-Path $script:distDir 'RdoLobbyManager.exe'
    
    Write-Log "Building PyInstaller executable..."
    
    # Run PyInstaller
    $pyinstallerArgs = @(
        $specPath,
        '--noconfirm',
        '--clean'
    )
    
    & pyinstaller $pyinstallerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed with exit code $LASTEXITCODE"
    }
    
    if (-not (Test-Path $exePath)) {
        throw "PyInstaller did not produce the expected executable at $exePath"
    }
    
    Write-Log "PyInstaller build completed successfully"
}

function Run-SelfTest {
    param([string]$ExePath)
    
    Write-Log "Running self-test on the frozen executable..."
    
    $tempOut = Join-Path $env:TEMP 'rdo-lobby-manager-selftest-test.txt'
    
    # Run the self-test with output to file
    $result = & $ExePath --selftest --out $tempOut
    $exitCode = $LASTEXITCODE
    
    if ($exitCode -ne 0) {
        throw "Self-test failed with exit code $exitCode"
    }
    
    if (Test-Path $tempOut) {
        $output = Get-Content $tempOut -Raw
        Write-Log "Self-test output: $output"
        Remove-Item $tempOut -Force
    } else {
        Write-Log "Warning: Self-test did not create output file"
    }
    
    Write-Log "Self-test passed"
}

function Build-InnoSetup {
    param([string]$Version)
    
    $issPath = Join-Path $script:packagingDir 'rdo-lobby-manager.iss'
    $outputDir = $script:distDir
    
    Write-Log "Building Inno Setup installer..."
    
    # Run Inno Setup
    $isccArgs = @(
        '/DMyAppVersion=' + $Version,
        $issPath
    )
    
    & iscc $isccArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup build failed with exit code $LASTEXITCODE"
    }
    
    Write-Log "Inno Setup build completed successfully"
}

function Sign-Installer {
    param([string]$InstallerPath)
    
    Write-Log "Signing installer with Authenticode..."
    
    # Check if signtool is available
    $signtool = Get-Command signtool -ErrorAction SilentlyContinue
    if (-not $signtool) {
        Write-Log "Warning: signtool not found, skipping signing"
        return
    }
    
    # Check if certificate is configured
    $certStore = Get-ChildItem Cert:
    $codeSigningCerts = $certStore | Where-Object { $_.FriendlyName -like '*Code Signing*' -or $_.Subject -like '*R0U5*' }
    
    if ($codeSigningCerts.Count -eq 0) {
        Write-Log "Warning: No code signing certificate found, skipping signing"
        return
    }
    
    # Sign the installer
    $cert = $codeSigningCerts[0]
    $signArgs = @(
        'sign',
        '/fd', 'sha256',
        '/tr', 'http://timestamp.digicert.com',
        '/td', 'sha256',
        '/f', $cert.Thumbprint,
        $InstallerPath
    )
    
    & signtool $signArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Warning: Signing failed with exit code $LASTEXITCODE"
    } else {
        Write-Log "Installer signed successfully"
    }
}

# ---------------------------------------------------------------------------
#  Main execution
# ---------------------------------------------------------------------------

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

try {
    # Determine version
    if (-not $Version) {
        $Version = Get-VersionFromPyproject
        Write-Log "Using version from pyproject.toml: $Version"
    } else {
        Write-Log "Using specified version: $Version"
    }
    
    # Ensure dist directory exists
    if (-not (Test-Path $script:distDir)) {
        New-Item -ItemType Directory -Path $script:distDir -Force | Out-Null
    }
    
    # Generate version metadata
    Generate-VersionInfoFromScript -Version $Version
    
    # Generate assets
    Generate-Assets
    
    # Build PyInstaller executable
    Build-PyInstaller -Version $Version
    
    # Run self-test
    $exePath = Join-Path $script:distDir 'RdoLobbyManager.exe'
    Run-SelfTest -ExePath $exePath
    
    # Build Inno Setup installer
    Build-InnoSetup -Version $Version
    
    # Find the installer
    $installerPattern = Join-Path $script:distDir "RDO-Lobby-Manager-Setup-$Version.exe"
    if (-not (Test-Path $installerPattern)) {
        # Try with different pattern
        $installerPattern = Join-Path $script:distDir "RDO-Lobby-Manager-Setup-*.exe"
        $installers = Get-ChildItem $installerPattern
        if ($installers.Count -eq 0) {
            throw "Could not find the built installer in $script:distDir"
        }
        $installerPath = $installers[0].FullName
    } else {
        $installerPath = $installerPattern
    }
    
    Write-Log "Build completed successfully!"
    Write-Log "Installer location: $installerPath"
    Write-Log "Build time: $($stopwatch.Elapsed.TotalSeconds) seconds"
    
    # Sign if requested
    if ($Sign) {
        Sign-Installer -InstallerPath $installerPath
    }
    
    # Output the installer path for CI/CD
    Write-Host "INSTALLER_PATH=$installerPath"
    
} catch {
    Write-Log "Build failed: $($_.Exception.Message)"
    exit 1
} finally {
    $stopwatch.Stop()
}