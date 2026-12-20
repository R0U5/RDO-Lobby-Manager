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
$script:venvDir = Join-Path $script:root '.venv'
$script:venvPy = Join-Path $script:venvDir 'Scripts\python.exe'

# ---------------------------------------------------------------------------
#  Helper functions
# ---------------------------------------------------------------------------

function Write-Log {
    param([string]$Message)
    $timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Write-Host "[$timestamp] $Message"
}

function Get-BuildPython {
    # Prefer the build venv's interpreter once it exists. The ambient
    # interpreter is only a bootstrap for creating the venv.
    if (Test-Path $script:venvPy) { return $script:venvPy }
    $ambient = Get-Command python -ErrorAction SilentlyContinue
    if (-not $ambient) { $ambient = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($ambient) { return $ambient.Source }
    return $null
}

function Initialize-BuildVenv {
    # The build has to be a self-sufficient one-command build: create (or
    # reuse) a .venv beside pyproject.toml and install the package plus its
    # [build] extra -- PyInstaller, Pillow -- into it. Depending on whatever
    # happened to be on the ambient PATH is what let a stale or missing
    # PyInstaller through.
    if (-not (Test-Path $script:venvPy)) {
        $ambient = Get-Command python -ErrorAction SilentlyContinue
        if (-not $ambient) { $ambient = Get-Command python3 -ErrorAction SilentlyContinue }
        if (-not $ambient) {
            throw "Python 3.12+ is required to create the build venv but was not found on PATH."
        }
        Write-Log "Creating build virtual environment at $script:venvDir"
        & $ambient.Source -m venv $script:venvDir
        if ($LASTEXITCODE -ne 0) { throw "venv creation failed (exit $LASTEXITCODE)" }
    } else {
        Write-Log "Reusing existing build virtual environment at $script:venvDir"
    }

    Write-Log "Upgrading pip in the build venv..."
    & $script:venvPy -m pip install --upgrade pip --quiet
    if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed (exit $LASTEXITCODE)" }

    # The editable target may contain spaces, so keep it as one argument.
    $editableTarget = $script:root + '[build]'
    Write-Log "Installing rdo-lobby-manager[build] (editable) into the build venv..."
    & $script:venvPy -m pip install -e $editableTarget --quiet
    if ($LASTEXITCODE -ne 0) {
        throw "pip install -e `"$editableTarget`" failed (exit $LASTEXITCODE)"
    }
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

function ConvertTo-VersionTuple {
    param([string]$Version)

    $numbers = [regex]::Matches($Version, '\d+') | ForEach-Object { [int]$_.Value }
    $parts = @($numbers | Select-Object -First 4)
    while ($parts.Count -lt 4) { $parts += 0 }
    return ($parts -join ', ')
}

function Generate-VersionInfo {
    param([string]$Version)

    $versionInfoPath = Join-Path $script:packagingDir 'version_info.txt'
    $tuple = ConvertTo-VersionTuple -Version $Version

    # PyInstaller executes this file as Python; it must define VSVersionInfo,
    # not an INI [Metadata] block. This mirrors make_version_info.py so the
    # fallback produces the same resource when Python is unavailable.
    $versionInfo = @"
# UTF-8
#
# Generated by packaging/build-installer.ps1 -- do not edit by hand.
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($tuple),
    prodvers=($tuple),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0),
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'R0U5'),
            StringStruct('FileDescription', 'RDO Lobby Manager'),
            StringStruct('FileVersion', '$Version'),
            StringStruct('InternalName', 'RdoLobbyManager'),
            StringStruct('LegalCopyright', 'MIT'),
            StringStruct('OriginalFilename', 'RdoLobbyManager.exe'),
            StringStruct('ProductName', 'RDO Lobby Manager'),
            StringStruct('ProductVersion', '$Version'),
          ],
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"@

    $versionInfo | Set-Content -LiteralPath $versionInfoPath -Encoding ASCII
    Write-Log "Generated version_info.txt with version $Version"
}

function Generate-VersionInfoFromScript {
    param([string]$Version)
    
    $makeVersionInfoPath = Join-Path $script:packagingDir 'make_version_info.py'
    if (Test-Path $makeVersionInfoPath) {
        Write-Log "Generating version_info.txt using make_version_info.py..."
        
        # Run the Python script with the build venv interpreter.
        $python = Get-BuildPython
        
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

    $python = Get-BuildPython
    if (-not $python) {
        throw "Python is required to generate installer assets. Install Python and Pillow, then retry."
    }

    & $python -c "import PIL" 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Pillow is required to generate installer assets. Install it with: python -m pip install Pillow"
    }

    $makeAssetsPath = Join-Path $script:packagingDir 'make_assets.py'
    if (-not (Test-Path $makeAssetsPath)) {
        throw "Asset generator not found at $makeAssetsPath"
    }

    Write-Log "Generating installer assets with Pillow..."
    & $python $makeAssetsPath
    if ($LASTEXITCODE -ne 0) {
        throw "make_assets.py failed with exit code $LASTEXITCODE"
    }
}

function Build-PyInstaller {
    param([string]$Version)
    
    $specPath = Join-Path $script:packagingDir 'rdo-lobby-manager.spec'
    $exePath = Join-Path $script:distDir 'RdoLobbyManager.exe'
    
    Write-Log "Building PyInstaller executable..."
    
    # Run PyInstaller. --distpath/--workpath are pinned to the repo root so
    # the output lands where the .iss and the rest of this script expect it,
    # regardless of the caller's current directory.
    $pyinstallerArgs = @(
        $specPath,
        '--noconfirm',
        '--clean',
        '--distpath', $script:distDir,
        '--workpath', (Join-Path $script:root 'build')
    )
    
    # Run the venv's PyInstaller so a stale global install cannot build the exe.
    & $script:venvPy -m PyInstaller $pyinstallerArgs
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
    if (Test-Path $tempOut) { Remove-Item $tempOut -Force }

    # The exe is a GUI-subsystem binary (console=False); invoking it with &
    # does not reliably populate $LASTEXITCODE. Start-Process -Wait -PassThru
    # gives us the real exit code.
    $proc = Start-Process -FilePath $ExePath -ArgumentList "--selftest --out `"$tempOut`"" -Wait -PassThru
    if ($proc.ExitCode -ne 0) {
        throw "Self-test failed with exit code $($proc.ExitCode)"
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

function Get-IsccSearchPaths {
    # The places Inno Setup 6 installs ISCC.exe on a normal Windows box.
    # Returned so both the lookup and the "not found" message agree.
    $paths = @()
    if (${env:ProgramFiles(x86)}) {
        $paths += (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe')
    }
    if ($env:ProgramFiles) {
        $paths += (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
    }
    if ($env:LOCALAPPDATA) {
        $paths += (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
    }
    return $paths
}

function Get-IsccPath {
    # Locate the Inno Setup command-line compiler. We never download or run
    # an installer for it (no-download-primitive rule); if it is missing the
    # caller prints exactly what to install and where to get it.
    foreach ($candidate in (Get-IsccSearchPaths)) {
        if (Test-Path $candidate) { return $candidate }
    }
    $onPath = Get-Command iscc -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    return $null
}

function Build-InnoSetup {
    param([string]$Version)
    
    $issPath = Join-Path $script:packagingDir 'rdo-lobby-manager.iss'
    $outputDir = $script:distDir
    
    Write-Log "Building Inno Setup installer..."
    
    # One-command build: find ISCC, or tell the user exactly what to install.
    # We deliberately do not auto-download or run an installer for it.
    $iscc = Get-IsccPath
    if (-not $iscc) {
        $searched = (Get-IsccSearchPaths) -join '; '
        throw ("Inno Setup 6 (ISCC.exe) was not found. Install it from " +
               "https://jrsoftware.org/isdl.php and re-run this script. " +
               "Searched: $searched; and PATH.")
    }
    Write-Log "Using Inno Setup compiler: $iscc"
    
    # Run Inno Setup
    $isccArgs = @(
        '/DMyAppVersion=' + $Version,
        $issPath
    )
    
    & $iscc $isccArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup build failed with exit code $LASTEXITCODE"
    }
    
    Write-Log "Inno Setup build completed successfully"
}

function Sign-Installer {
    param([string]$InstallerPath)
    
    Write-Log "Signing installer with Authenticode..."
    
    # -Sign was requested, so a silent unsigned build is a failed build.
    $signtool = Get-Command signtool -ErrorAction SilentlyContinue
    if (-not $signtool) {
        throw "Signing requested (-Sign) but signtool was not found on PATH. Install the Windows SDK or build without -Sign."
    }
    
    # Look for a code-signing certificate in the user and machine stores.
    $codeSigningCerts = @()
    foreach ($store in @('Cert:\CurrentUser\My', 'Cert:\LocalMachine\My')) {
        if (Test-Path $store) {
            $codeSigningCerts += Get-ChildItem $store | Where-Object {
                $_.HasPrivateKey -and (
                    $_.FriendlyName -like '*Code Signing*' -or
                    $_.Subject -like '*R0U5*'
                )
            }
        }
    }

    if ($codeSigningCerts.Count -eq 0) {
        throw "Signing requested (-Sign) but no code signing certificate was found in the user or machine store. Install a code signing certificate or build without -Sign."
    }

    # Sign the installer. /sha1 selects the certificate by thumbprint from the
    # store; /f expects a certificate FILE, which we do not have.
    $cert = $codeSigningCerts[0]
    $signArgs = @(
        'sign',
        '/fd', 'sha256',
        '/tr', 'https://timestamp.digicert.com',
        '/td', 'sha256',
        '/sha1', $cert.Thumbprint,
        $InstallerPath
    )
    
    & signtool $signArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Signing failed with exit code $LASTEXITCODE. The installer was built but is not signed."
    }
    Write-Log "Installer signed successfully"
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

    # The version is interpolated into file names and an Inno /D define;
    # constrain it before it reaches either.
    if ($Version -notmatch '^[0-9A-Za-z.\-]+$') {
        throw "Invalid version '$Version': only letters, digits, dots, and hyphens are allowed."
    }

    # Self-sufficient build: create/reuse .venv and install [build] into it.
    Initialize-BuildVenv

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

    # Publish a checksum for the exact artifact (post-signing, so it matches
    # what is uploaded and attached to the release).
    $installerHash = (Get-FileHash -Algorithm SHA256 -Path $installerPath).Hash.ToLowerInvariant()
    $sumsPath = Join-Path $script:distDir 'SHA256SUMS.txt'
    "$($(Split-Path -Leaf $installerPath))  $installerHash" | Set-Content -LiteralPath $sumsPath -Encoding ASCII
    Write-Log "SHA256: $installerHash"
    Write-Log "Sums: $sumsPath"

    # Output the installer path for CI/CD
    Write-Host "INSTALLER_PATH=$installerPath"
    
} catch {
    Write-Log "Build failed: $($_.Exception.Message)"
    exit 1
} finally {
    $stopwatch.Stop()
}