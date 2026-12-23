# Primer arranque del Windows de prueba: deja entrar por SSH (solo con la llave del servidor).
$ErrorActionPreference = 'Stop'
Start-Transcript C:\setup.log -Append
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0

for ($i = 0; $i -lt 30; $i++) {   # la red puede tardar en el primer arranque
    try { Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0; break } catch { Start-Sleep 20 }
}
Set-Service sshd -StartupType Automatic
Start-Service sshd

$llave = Join-Path $PSScriptRoot 'id_vm.pub'
$destino = 'C:\ProgramData\ssh\administrators_authorized_keys'
Copy-Item $llave $destino -Force
icacls $destino /inheritance:r /grant 'Administrators:F' 'SYSTEM:F'
(Get-Content C:\ProgramData\ssh\sshd_config) -replace '^#?PasswordAuthentication .*', 'PasswordAuthentication no' |
    Set-Content C:\ProgramData\ssh\sshd_config
New-ItemProperty HKLM:\SOFTWARE\OpenSSH -Name DefaultShell -PropertyType String -Force `
    -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
# La red virtual queda como "publica": la regla de fabrica solo abre en "privada".
Set-NetFirewallRule -Name OpenSSH-Server-In-TCP -Profile Any
Restart-Service sshd
Stop-Transcript
