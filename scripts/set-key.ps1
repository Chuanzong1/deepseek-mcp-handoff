# Run this yourself in PowerShell. The secret is never printed or passed as an argument.
$taskSecret = Read-Host 'DeepSeek API key (hidden input)' -AsSecureString
$taskPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($taskSecret)
try {
    $taskPlain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($taskPointer)
    if ([string]::IsNullOrWhiteSpace($taskPlain)) { throw 'Empty key; nothing saved.' }
    [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $taskPlain, 'User')
    [Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', $taskPlain, 'Process')
    Write-Output 'Saved DEEPSEEK_API_KEY for your Windows user. Fully exit and restart Codex.'
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($taskPointer)
    $taskPlain = $null
    $taskSecret.Dispose()
}
