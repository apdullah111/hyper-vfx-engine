# Download the DXVK release DLLs into hypervfx/assets/wrappers/dxvk/.
# A failure here must not fail the build: the app simply ships without wrappers
# and says so when a game needs one.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root 'hypervfx/assets/wrappers/dxvk'
New-Item -ItemType Directory -Force -Path (Join-Path $dest 'x64') | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $dest 'x86') | Out-Null

try {
    $headers = @{ 'User-Agent' = 'hyper-vfx-engine-build' }
    if ($env:GITHUB_TOKEN) { $headers['Authorization'] = "Bearer $env:GITHUB_TOKEN" }
    $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/doitsujin/dxvk/releases/latest' -Headers $headers
    $asset = $release.assets | Where-Object { $_.name -like '*.tar.gz' } | Select-Object -First 1
    if (-not $asset) { throw 'no tar.gz asset in the latest DXVK release' }
    $tarball = Join-Path $env:RUNNER_TEMP 'dxvk.tar.gz'
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $tarball -Headers $headers
    $extract = Join-Path $env:RUNNER_TEMP 'dxvk'
    New-Item -ItemType Directory -Force -Path $extract | Out-Null
    tar -xzf $tarball -C $extract
    $wanted = @('d3d9.dll', 'd3d10core.dll', 'd3d11.dll', 'dxgi.dll')
    foreach ($arch in @('x64', 'x86')) {
        $src = Join-Path $extract "dxvk-*/$arch"
        foreach ($dll in $wanted) {
            $file = Get-ChildItem -Path (Join-Path $extract '*') -Recurse -Filter $dll |
                    Where-Object { $_.DirectoryName -like "*\$arch" } | Select-Object -First 1
            if ($file) { Copy-Item $file.FullName (Join-Path $dest "$arch/$dll") -Force }
        }
    }
    $license = Get-ChildItem -Path (Join-Path $extract '*') -Recurse -Filter 'LICENSE' | Select-Object -First 1
    if ($license) { Copy-Item $license.FullName (Join-Path $dest 'LICENSE') -Force }
    Write-Host "DXVK $($release.tag_name) staged"
    Get-ChildItem -Recurse $dest | Select-Object FullName, Length | Format-Table -AutoSize
} catch {
    Write-Warning "DXVK download failed, building without wrappers: $_"
}
