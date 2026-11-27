& {
    $ErrorActionPreference = 'Stop'
    $null = Get-Command git -CommandType Application
    $python = Get-Command py -CommandType Application -ErrorAction SilentlyContinue
    $pythonArgs = @()
    if ($python) {
        $pythonArgs = @('-3')
    } else {
        $python = Get-Command python -CommandType Application
    }

    $installer = [IO.Path]::GetTempFileName()
    try {
        $url = 'https://raw.githubusercontent.com/cookiekop/coding-framework/main/scripts/install.py'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $installer
        & $python.Source @pythonArgs $installer
        if ($LASTEXITCODE -ne 0) {
            throw "cfw installer exited with code $LASTEXITCODE."
        }
    } finally {
        Remove-Item -LiteralPath $installer -Force
    }
}
