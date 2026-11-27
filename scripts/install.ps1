& {
    $ErrorActionPreference = 'Stop'
    $null = Get-Command git -CommandType Application
    $uv = Get-Command uv -CommandType Application

    $installer = [IO.Path]::GetTempFileName()
    try {
        $url = 'https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.py'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer
        & $uv.Source run --no-project --python 3.11 --script $installer
        if ($LASTEXITCODE -ne 0) {
            throw "cfw installer exited with code $LASTEXITCODE."
        }
    } finally {
        Remove-Item -LiteralPath $installer -Force
    }
}
