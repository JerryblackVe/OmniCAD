# Deja D:\PROGRAMA en la version mas nueva entre GitHub, la PC y la VPS (solo avance rapido: nunca pisa nada).
# VPS = el servidor de Oracle (remoto 'oracle'). Lo llama scripts/actualizar_y_abrir.bat. Sin internet o con la VPS apagada, sigue con lo que haya.
$ErrorActionPreference = 'Continue'
Set-Location (Join-Path $PSScriptRoot '..')
$env:GIT_SSH_COMMAND = 'ssh -o BatchMode=yes -o ConnectTimeout=8'
$fuentes = @(@{ Nombre = 'GitHub'; Remoto = 'origin' }, @{ Nombre = 'VPS'; Remoto = 'oracle' })

function Resumen($sha) { git log -1 --format='%h %cd' --date='format:%d/%m %H:%M' $sha }
$local = (git rev-parse HEAD).Trim()
Write-Host ("PC:     " + (Resumen $local))

$mejor = $null
foreach ($f in $fuentes) {
    git fetch -q $f.Remoto main 2>$null
    if ($LASTEXITCODE -ne 0) { Write-Host ("{0,-7} sin conexion: la salto" -f ($f.Nombre + ':')); continue }
    $sha = (git rev-parse FETCH_HEAD).Trim()
    $f.Sha = $sha
    Write-Host ("{0,-7} {1}" -f ($f.Nombre + ':'), (Resumen $sha))
    git merge-base --is-ancestor $local $sha 2>$null
    $adelante = ($LASTEXITCODE -eq 0) -and ($sha -ne $local)
    git merge-base --is-ancestor $sha $local 2>$null
    $atras = ($LASTEXITCODE -eq 0)
    if ($adelante) {
        if (-not $mejor) { $mejor = $f } else {
            git merge-base --is-ancestor $mejor.Sha $sha 2>$null
            if ($LASTEXITCODE -eq 0) { $mejor = $f }
        }
    } elseif (-not $atras) {
        Write-Host ("[!] {0} y la PC se separaron (cada una tiene commits que la otra no): no los junto solo." -f $f.Nombre)
    }
}

if ($mejor) {
    git merge --ff-only -q $mejor.Sha 2>$null
    if ($LASTEXITCODE -eq 0) { Write-Host ("Actualizado desde {0}: {1}" -f $mejor.Nombre, (Resumen $mejor.Sha)) }
    else { Write-Host "[!] No pude actualizar (hay cambios sin guardar que chocan): abro la version de la PC." }
} else {
    $sinSubir = (git rev-list --count '@{u}..HEAD' 2>$null)
    if ($sinSubir -and [int]$sinSubir -gt 0) { Write-Host "La PC ya tiene lo mas nuevo ($sinSubir commits todavia sin subir a GitHub)." }
    else { Write-Host "La PC ya tiene lo mas nuevo." }
}
exit 0
