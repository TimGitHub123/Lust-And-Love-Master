param(
    [switch]$ForceLlama,
    [switch]$ForceModel,
    [switch]$SkipVenv,
    [switch]$SkipComfyUI,
    [switch]$SkipVideoModel,
    [string]$VideoPreset = "",
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Write-Step([string]$Msg) {
    Write-Host ""
    Write-Host "==> $Msg" -ForegroundColor Cyan
}

function Write-Ok([string]$Msg) {
    Write-Host "    [OK] $Msg" -ForegroundColor Green
}

function Write-Warn([string]$Msg) {
    Write-Host "    [!] $Msg" -ForegroundColor Yellow
}

function Download-File([string]$Url, [string]$DestPath, [switch]$Resume) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        $argsList = @("-L", "--fail", "--progress-bar", "-o", $DestPath)
        if ($Resume) {
            $argsList = @("-L", "-C", "-", "--fail", "--progress-bar", "-o", $DestPath)
        }
        $argsList += $Url
        & $curl.Source @argsList
        if ($LASTEXITCODE -ne 0) {
            throw "curl.exe завершился с кодом $LASTEXITCODE при загрузке $Url"
        }
        return
    }
    Invoke-WebRequest -Uri $Url -OutFile $DestPath -UseBasicParsing
}

function Detect-GpuBackend([string]$Configured) {
    $mode = ($Configured | Out-String).Trim().ToLower()
    if ($mode -in @("cuda", "vulkan", "cpu")) {
        return $mode
    }
    $nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($nvidiaSmi) {
        try {
            & $nvidiaSmi.Source --query-gpu=name --format=csv,noheader 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                return "cuda"
            }
        } catch {}
    }
    try {
        $gpus = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
        foreach ($g in $gpus) {
            if ($g -match "NVIDIA") { return "cuda" }
            if ($g -match "AMD|Radeon|Intel.*Arc|Intel.*Iris|Intel.*UHD") { return "vulkan" }
        }
    } catch {}
    return "cpu"
}

function Find-PythonCmd {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            & $py.Source -3 --version 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { return @($py.Source, "-3") }
        } catch {}
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            try {
                $ver = & $cmd.Source --version 2>&1
                if ($LASTEXITCODE -eq 0 -and $ver -match "Python 3\.") {
                    return @($cmd.Source)
                }
            } catch {}
        }
    }
    throw "Python 3 не найден. Установите Python 3.11+ (отметив 'Add Python to PATH') и повторите запуск."
}

function Set-EnvValue([string]$Content, [string]$Key, [string]$Value) {
    $pattern = "(?m)^#?\s*$([regex]::Escape($Key))\s*=.*$"
    $replacement = "$Key=$Value"
    if ($Content -match $pattern) {
        return [regex]::Replace($Content, $pattern, $replacement, 1)
    }
    if ($Content.Length -gt 0 -and -not $Content.EndsWith("`n")) {
        $Content += "`r`n"
    }
    return "$Content$replacement`r`n"
}

function Select-LlamaAssetLinks([string[]]$Links, [string]$GpuBackend) {
    $main = $null
    $extra = $null

    if ($GpuBackend -eq "cuda") {
        $main = $Links | Where-Object { $_ -match "/llama-[^/]+-bin-win-cuda-12\.[^/]+-x64\.zip$" } | Select-Object -First 1
        if (-not $main) {
            $main = $Links | Where-Object { $_ -match "/llama-[^/]+-bin-win-cuda-[^/]+-x64\.zip$" } | Select-Object -First 1
        }
        if ($main) {
            $cudaVer = ""
            if ($main -match "cuda-([0-9]+\.[0-9]+)") { $cudaVer = $Matches[1] }
            if ($cudaVer) {
                $extra = $Links | Where-Object { $_ -match "/cudart-llama-bin-win-cuda-$([regex]::Escape($cudaVer))-x64\.zip$" } | Select-Object -First 1
            }
            if (-not $extra) {
                $extra = $Links | Where-Object { $_ -match "/cudart-llama-bin-win-cuda-[^/]+-x64\.zip$" } | Select-Object -First 1
            }
        }
    }

    if (-not $main -and $GpuBackend -in @("cuda", "vulkan")) {
        $main = $Links | Where-Object { $_ -match "/llama-[^/]+-bin-win-vulkan-x64\.zip$" } | Select-Object -First 1
    }

    if (-not $main) {
        $main = $Links | Where-Object { $_ -match "/llama-[^/]+-bin-win-cpu-x64\.zip$" } | Select-Object -First 1
    }

    return @{ Main = $main; Extra = $extra }
}

Write-Host "=====================================================" -ForegroundColor Magenta
Write-Host "  Lust & Love Master - Быстрое развёртывание (1-click)" -ForegroundColor Magenta
Write-Host "=====================================================" -ForegroundColor Magenta

$ConfigPath = Join-Path $ProjectRoot "setup_config.json"
if (-not (Test-Path $ConfigPath)) {
    throw "Не найден файл конфигурации setup_config.json в $ProjectRoot"
}
$Config = Get-Content -Path $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json

# ---------------------------------------------------------
# 1. Python venv & requirements.txt
# ---------------------------------------------------------
$VenvRel = if ($Config.python.venv_dir) { $Config.python.venv_dir } else { ".venv" }
$ReqRel = if ($Config.python.requirements_file) { $Config.python.requirements_file } else { "requirements.txt" }
$VenvDir = Join-Path $ProjectRoot $VenvRel
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$ReqPath = Join-Path $ProjectRoot $ReqRel

if (-not $SkipVenv) {
    Write-Step "1/4. Создание виртуального окружения ($VenvRel) и установка $ReqRel"
    if (-not (Test-Path $VenvPython)) {
        $pyCmd = Find-PythonCmd
        $pyExe = $pyCmd[0]
        $pyArgs = @()
        if ($pyCmd.Length -gt 1) { $pyArgs += $pyCmd[1..($pyCmd.Length - 1)] }
        $pyArgs += @("-m", "venv", $VenvDir)
        & $pyExe @pyArgs
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать виртуальное окружение $VenvDir" }
        Write-Ok "Создано окружение $VenvDir"
    } else {
        Write-Ok "Найдено существующее окружение $VenvDir"
    }

    Write-Host "    Обновляю pip и устанавливаю пакеты из $ReqRel..."
    & $VenvPython -m pip install --upgrade pip --quiet
    if (Test-Path $ReqPath) {
        & $VenvPython -m pip install -r $ReqPath
    } else {
        throw "Не найден файл зависимостей: $ReqPath"
    }
    if ($LASTEXITCODE -ne 0) { throw "Ошибка установки зависимостей из $ReqRel" }
    Write-Ok "Все зависимости из $ReqRel установлены"
}

# ---------------------------------------------------------
# 2. Download & install llama-server next to backend/frontend
# ---------------------------------------------------------
$LlamaRel = if ($Config.llama_cpp.install_dir) { $Config.llama_cpp.install_dir } else { "llama-server" }
$LlamaDir = Join-Path $ProjectRoot $LlamaRel
$LlamaExe = Join-Path $LlamaDir "llama-server.exe"

Write-Step "2/4. Установка llama-server в .\$LlamaRel\"
if ((Test-Path $LlamaExe) -and (-not $ForceLlama)) {
    Write-Ok "llama-server.exe уже установлен: $LlamaExe (используйте -ForceLlama для переустановки)"
} else {
    $GpuBackend = Detect-GpuBackend $Config.llama_cpp.backend
    Write-Host "    Выбранный бэкенд ускорения: $GpuBackend"

    $ReleaseTag = if ($Config.llama_cpp.release_tag) { ($Config.llama_cpp.release_tag | Out-String).Trim() } else { "latest" }
    $ReleasesPageUrl = "https://github.com/ggml-org/llama.cpp/releases"
    $GitHubOrigin = ([Uri]$ReleasesPageUrl).GetLeftPart([System.UriPartial]::Authority)
    $Headers = @{ "User-Agent" = "LustLoveMaster-Setup/1.0" }

    $CandidateTags = @()
    if ($ReleaseTag -ne "latest") {
        $CandidateTags = @($ReleaseTag)
    } else {
        Write-Host "    Ищу последнюю сборку ggml-org/llama.cpp с бинарниками для Windows..."
        $relHtml = (Invoke-WebRequest -Uri $ReleasesPageUrl -Headers $Headers -UseBasicParsing).Content
        $tagMatches = [regex]::Matches($relHtml, '/ggml-org/llama\.cpp/releases/tag/([^"''\s<>]+)')
        $seenTags = @{}
        foreach ($m in $tagMatches) {
            $t = $m.Groups[1].Value
            if (-not $seenTags.ContainsKey($t)) {
                $seenTags[$t] = $true
                $CandidateTags += $t
            }
            if ($CandidateTags.Count -ge 10) { break }
        }
    }

    $SelectedTag = $null
    $MainAssetUrl = $null
    $ExtraAssetUrl = $null

    foreach ($tag in $CandidateTags) {
        $expandedUrl = "$ReleasesPageUrl/expanded_assets/$tag"
        try {
            $assetsHtml = (Invoke-WebRequest -Uri $expandedUrl -Headers $Headers -UseBasicParsing).Content
        } catch {
            continue
        }
        $hrefMatches = [regex]::Matches($assetsHtml, 'href="(/ggml-org/llama\.cpp/releases/download/[^"]+\.zip)"')
        $links = @()
        foreach ($hm in $hrefMatches) {
            $links += ($GitHubOrigin + $hm.Groups[1].Value)
        }
        if ($links.Count -eq 0) { continue }
        $picked = Select-LlamaAssetLinks $links $GpuBackend
        if ($picked.Main) {
            $SelectedTag = $tag
            $MainAssetUrl = $picked.Main
            $ExtraAssetUrl = $picked.Extra
            break
        }
    }

    if (-not $MainAssetUrl) {
        throw "Не удалось найти Windows x64 архив llama.cpp среди последних релизов на $ReleasesPageUrl."
    }

    New-Item -ItemType Directory -Path $LlamaDir -Force | Out-Null
    $TempDir = Join-Path $env:TEMP ("llm_setup_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $TempDir -Force | Out-Null

    try {
        $MainFileName = Split-Path -Leaf $MainAssetUrl
        $MainZip = Join-Path $TempDir $MainFileName
        Write-Host "    Скачиваю $MainFileName ($SelectedTag)..."
        Download-File -Url $MainAssetUrl -DestPath $MainZip

        $ExtractDir = Join-Path $TempDir "extracted"
        Expand-Archive -Path $MainZip -DestinationPath $ExtractDir -Force

        $TopEntries = @(Get-ChildItem -Path $ExtractDir)
        $SourceCopyDir = if ($TopEntries.Count -eq 1 -and $TopEntries[0].PSIsContainer) {
            $TopEntries[0].FullName
        } else {
            $ExtractDir
        }
        Copy-Item -Path (Join-Path $SourceCopyDir "*") -Destination $LlamaDir -Recurse -Force

        if ($ExtraAssetUrl) {
            $ExtraFileName = Split-Path -Leaf $ExtraAssetUrl
            $ExtraZip = Join-Path $TempDir $ExtraFileName
            Write-Host "    Скачиваю CUDA runtime ($ExtraFileName)..."
            Download-File -Url $ExtraAssetUrl -DestPath $ExtraZip
            $ExtraExtract = Join-Path $TempDir "cudart"
            Expand-Archive -Path $ExtraZip -DestinationPath $ExtraExtract -Force
            Copy-Item -Path (Join-Path $ExtraExtract "*") -Destination $LlamaDir -Recurse -Force
        }
    } finally {
        Remove-Item -Path $TempDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    if (-not (Test-Path $LlamaExe)) {
        $Found = Get-ChildItem -Path $LlamaDir -Filter "llama-server.exe" -Recurse | Select-Object -First 1
        if ($Found) {
            Copy-Item -Path (Join-Path $Found.DirectoryName "*") -Destination $LlamaDir -Recurse -Force
        }
    }

    if (-not (Test-Path $LlamaExe)) {
        throw "После распаковки не найден $LlamaExe"
    }
    Write-Ok "llama-server ($SelectedTag, $GpuBackend) установлен в $LlamaDir"
}

# ---------------------------------------------------------
# 3. Download configured GGUF model into .\models\
# ---------------------------------------------------------
$ModelsRel = if ($Config.model.models_dir) { $Config.model.models_dir } else { "models" }
$ModelsDir = Join-Path $ProjectRoot $ModelsRel
New-Item -ItemType Directory -Path $ModelsDir -Force | Out-Null

$ModelUrl = ($Config.model.url | Out-String).Trim()
$HfRepo = ($Config.model.hf_repo | Out-String).Trim()
$HfFile = ($Config.model.hf_filename | Out-String).Trim()

$ModelFilename = ($Config.model.filename | Out-String).Trim()
if (-not $ModelFilename -and $HfFile) {
    $ModelFilename = Split-Path -Leaf $HfFile
}
if (-not $ModelFilename -and $ModelUrl) {
    $cleanPath = ($ModelUrl -split "\?")[0]
    $ModelFilename = Split-Path -Leaf $cleanPath
}

Write-Step "3/4. Загрузка локальной модели в .\$ModelsRel\"
if (-not $ModelUrl -and (-not $HfRepo -or -not $HfFile)) {
    Write-Warn "В setup_config.json не указана модель (model.url или model.hf_repo + model.hf_filename) - загрузка пропущена."
} else {
    $ModelDestPath = Join-Path $ModelsDir $ModelFilename
    $SkipExists = ($Config.model.skip_if_exists -ne $false)
    if ((Test-Path $ModelDestPath) -and $SkipExists -and (-not $ForceModel)) {
        $sizeGb = [math]::Round((Get-Item $ModelDestPath).Length / 1GB, 2)
        Write-Ok "Модель уже скачана: $ModelFilename ($sizeGb ГБ)"
    } elseif ($ModelUrl) {
        $PartPath = "$ModelDestPath.part"
        Write-Host "    Модель: $ModelFilename"
        Write-Host "    Источник: $ModelUrl"
        Write-Host "    (поддерживается докачка при обрыве связи)"
        Download-File -Url $ModelUrl -DestPath $PartPath -Resume
        Move-Item -Path $PartPath -Destination $ModelDestPath -Force
        $sizeGb = [math]::Round((Get-Item $ModelDestPath).Length / 1GB, 2)
        Write-Ok "Модель сохранена: $ModelDestPath ($sizeGb ГБ)"
    } else {
        Write-Host "    Модель: $HfRepo / $HfFile"
        Write-Host "    Скачиваю через huggingface_hub (поддерживается докачка и проверка целостности)..."
        if (-not (Test-Path $VenvPython)) {
            throw "Для загрузки через Hugging Face требуется виртуальное окружение $VenvPython (не используйте -SkipVenv при первой установке)."
        }
        & $VenvPython -c "import huggingface_hub" 2>$null
        if ($LASTEXITCODE -ne 0) {
            & $VenvPython -m pip install --quiet huggingface_hub
        }
        $pyDl = @'
import os, shutil
from huggingface_hub import hf_hub_download
downloaded = hf_hub_download(
    repo_id=os.environ['SETUP_HF_REPO'],
    filename=os.environ['SETUP_HF_FILE'],
    local_dir=os.environ['SETUP_MODELS_DIR'],
)
target = os.environ['SETUP_MODEL_DEST']
if os.path.abspath(downloaded) != os.path.abspath(target):
    shutil.move(downloaded, target)
print('Downloaded:', target)
'@
        $env:SETUP_HF_REPO = $HfRepo
        $env:SETUP_HF_FILE = $HfFile
        $env:SETUP_MODELS_DIR = $ModelsDir
        $env:SETUP_MODEL_DEST = $ModelDestPath
        $tmpDlPy = Join-Path $env:TEMP "setup_hf_llm_dl.py"
        [System.IO.File]::WriteAllText($tmpDlPy, $pyDl, (New-Object System.Text.UTF8Encoding($false)))
        try {
            & $VenvPython $tmpDlPy
            if ($LASTEXITCODE -ne 0) { throw "Не удалось скачать модель $HfRepo / $HfFile" }
        } finally {
            Remove-Item $tmpDlPy -ErrorAction SilentlyContinue
        }
        $sizeGb = [math]::Round((Get-Item $ModelDestPath).Length / 1GB, 2)
        Write-Ok "Модель сохранена: $ModelDestPath ($sizeGb ГБ)"
    }
}

# ---------------------------------------------------------
# 4. Deploy ComfyUI & Qwen-Image 2.1 (No Filter / Heretic)
# ---------------------------------------------------------
$ComfyRel = if ($Config.comfyui -and $Config.comfyui.install_dir) { $Config.comfyui.install_dir } else { "comfyui" }
$ComfyDir = Join-Path $ProjectRoot $ComfyRel
$ComfyMainPy = Join-Path $ComfyDir "main.py"

Write-Step "4/5. Развёртывание ComfyUI и модели Qwen-Image 2.1 (No Filter / Heretic)"
if ($SkipComfyUI -or ($Config.comfyui -and $Config.comfyui.enabled -eq $false)) {
    Write-Warn "Установка ComfyUI пропущена по настройкам / флагу -SkipComfyUI."
} else {
    if (Test-Path $ComfyMainPy) {
        Write-Ok "ComfyUI уже установлен в .\$ComfyRel\"
    } else {
        $gitCmd = Get-Command git -ErrorAction SilentlyContinue
        if (-not $gitCmd) {
            throw "Для установки ComfyUI требуется Git (git.exe не найден в PATH). Установите Git for Windows и повторите запуск."
        }
        $ComfyRepo = if ($Config.comfyui.repo_url) { $Config.comfyui.repo_url } else { "https://github.com/comfy-org/comfyui" }
        Write-Host "    Клонирую ComfyUI из $ComfyRepo в .\$ComfyRel\ ..."
        & $gitCmd.Source clone --depth 1 $ComfyRepo $ComfyDir
        if ($LASTEXITCODE -ne 0) { throw "Не удалось клонировать ComfyUI." }
        Write-Ok "ComfyUI склонирован в $ComfyDir"
    }

    $ComfyVenvDir = Join-Path $ComfyDir ".venv"
    $ComfyPython = Join-Path $ComfyVenvDir "Scripts\python.exe"
    if (-not (Test-Path $ComfyPython)) {
        $PyCmd = Find-PythonCmd
        $PyExe = $PyCmd[0]
        $PyArgs = @()
        if ($PyCmd.Length -gt 1) { $PyArgs = $PyCmd[1..($PyCmd.Length - 1)] }
        Write-Host "    Создаю отдельное виртуальное окружение для ComfyUI (.\$ComfyRel\.venv)..."
        & $PyExe @PyArgs -m venv $ComfyVenvDir
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать .venv для ComfyUI." }
        & $ComfyPython -m pip install --upgrade pip
        $GpuForTorch = Detect-GpuBackend "auto"
        if ($GpuForTorch -eq "cuda") {
            Write-Host "    Устанавливаю PyTorch (CUDA) для ComfyUI..."
            & $ComfyPython -m pip install --upgrade --force-reinstall torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
        } else {
            Write-Host "    Устанавливаю PyTorch (CPU) для ComfyUI..."
            & $ComfyPython -m pip install torch torchvision torchaudio
        }
        $ComfyReq = Join-Path $ComfyDir "requirements.txt"
        if (Test-Path $ComfyReq) {
            Write-Host "    Устанавливаю зависимости ComfyUI (requirements.txt)..."
            if ($GpuForTorch -eq "cuda") {
                & $ComfyPython -m pip install -r $ComfyReq --extra-index-url https://download.pytorch.org/whl/cu128
            } else {
                & $ComfyPython -m pip install -r $ComfyReq
            }
            if ($LASTEXITCODE -ne 0) { throw "Ошибка установки зависимостей ComfyUI." }
        }
        Write-Ok "Окружение ComfyUI готово"
    } else {
        Write-Ok "Окружение ComfyUI (.\$ComfyRel\.venv) уже существует"
    }

    function Download-ComfyHfFile {
        param(
            [Parameter(Mandatory=$true)]$FileItem,
            [Parameter(Mandatory=$true)][string]$ComfyBaseDir,
            [Parameter(Mandatory=$true)][string]$PythonExe,
            [bool]$SkipIfExists = $true
        )
        $TargetFull = Join-Path $ComfyBaseDir $FileItem.target_rel
        $TargetDir = Split-Path -Parent $TargetFull
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
        if ((Test-Path $TargetFull) -and $SkipIfExists -and (-not $ForceModel)) {
            $fSizeGb = [math]::Round((Get-Item $TargetFull).Length / 1GB, 2)
            Write-Ok "Уже скачано (пропуск): $($FileItem.target_rel) ($fSizeGb ГБ)"
            return
        }
        Write-Host "    Скачиваю $($FileItem.label): $($FileItem.hf_repo) / $($FileItem.hf_filename)"
        $pyHfDl = @'
import os, shutil
from huggingface_hub import hf_hub_download
target = os.path.abspath(os.environ['SETUP_IMG_DEST'])
target_dir = os.path.abspath(os.path.dirname(target))
downloaded = os.path.abspath(hf_hub_download(
    repo_id=os.environ['SETUP_IMG_REPO'],
    filename=os.environ['SETUP_IMG_FILE'],
    local_dir=target_dir,
))
if downloaded != target:
    shutil.move(downloaded, target)
    cur_dir = os.path.dirname(downloaded)
    while cur_dir and os.path.abspath(cur_dir) != target_dir and cur_dir.startswith(target_dir):
        try:
            os.rmdir(cur_dir)
        except OSError:
            break
        cur_dir = os.path.dirname(cur_dir)
print('Saved:', target)
'@
        $env:SETUP_IMG_REPO = $FileItem.hf_repo
        $env:SETUP_IMG_FILE = $FileItem.hf_filename
        $env:SETUP_IMG_DEST = $TargetFull
        $tmpHfPy = Join-Path $env:TEMP "setup_hf_comfy_dl.py"
        [System.IO.File]::WriteAllText($tmpHfPy, $pyHfDl, (New-Object System.Text.UTF8Encoding($false)))
        try {
            & $PythonExe $tmpHfPy
            if ($LASTEXITCODE -ne 0) { throw "Не удалось скачать $($FileItem.hf_repo) / $($FileItem.hf_filename)" }
        } finally {
            Remove-Item $tmpHfPy -ErrorAction SilentlyContinue
        }
        $fSizeGb = [math]::Round((Get-Item $TargetFull).Length / 1GB, 2)
        Write-Ok "Сохранено: $($FileItem.target_rel) ($fSizeGb ГБ)"
    }

    function Ensure-HfHubInstalled([string]$PythonExe) {
        if (-not (Test-Path $PythonExe)) {
            throw "Для загрузки файлов моделей требуется окружение $PythonExe"
        }
        & $PythonExe -c "import huggingface_hub" 2>$null
        if ($LASTEXITCODE -ne 0) {
            & $PythonExe -m pip install --quiet huggingface_hub
        }
    }

    # Скачивание файлов Qwen-Image 2.1 (Diffusion + VAE + Heretic Text Encoder) без дублей
    if ($Config.image_model -and $Config.image_model.files) {
        Ensure-HfHubInstalled $VenvPython
        $SkipImgExists = ($Config.image_model.skip_if_exists -ne $false)
        foreach ($fItem in $Config.image_model.files) {
            Download-ComfyHfFile -FileItem $fItem -ComfyBaseDir $ComfyDir -PythonExe $VenvPython -SkipIfExists $SkipImgExists
        }
    }

    # Скачивание файлов видеомоделей Wan 2.2 / Wan 2.1 + ускоряющая LoRA
    if ($SkipVideoModel -or ($Config.video_model -and $Config.video_model.enabled -eq $false)) {
        Write-Warn "Загрузка видеомоделей Wan пропущена по настройкам / флагу -SkipVideoModel."
    } elseif ($Config.video_model -and $Config.video_model.presets) {
        Ensure-HfHubInstalled $VenvPython
        $SkipVidExists = ($Config.video_model.skip_if_exists -ne $false)
        $SelectedPreset = if (-not [string]::IsNullOrWhiteSpace($VideoPreset)) {
            $VideoPreset.Trim().ToLower()
        } elseif ($Config.video_model.active_preset) {
            [string]$Config.video_model.active_preset
        } else {
            "wan22_5b"
        }

        $PresetKeys = @()
        if ($SelectedPreset -eq "all") {
            $PresetKeys = @($Config.video_model.presets.PSObject.Properties | ForEach-Object { $_.Name })
        } elseif ($Config.video_model.presets.PSObject.Properties.Name -contains $SelectedPreset) {
            $PresetKeys = @($SelectedPreset)
        } else {
            $Avail = ($Config.video_model.presets.PSObject.Properties.Name -join ", ")
            throw "Неизвестный пресет видеомодели '$SelectedPreset'. Доступные значения: $Avail, all."
        }

        $SeenTargets = @{}
        foreach ($pKey in $PresetKeys) {
            $pObj = $Config.video_model.presets.$pKey
            Write-Host "    Пресет видео: $($pObj.name) [$pKey]" -ForegroundColor Cyan
            foreach ($vItem in $pObj.files) {
                $normRel = [string]$vItem.target_rel
                if ($SeenTargets.ContainsKey($normRel)) {
                    Write-Ok "Общий файл уже обработан (пропуск дубля): $normRel"
                    continue
                }
                $SeenTargets[$normRel] = $true
                Download-ComfyHfFile -FileItem $vItem -ComfyBaseDir $ComfyDir -PythonExe $VenvPython -SkipIfExists $SkipVidExists
            }
        }
    }
}

# ---------------------------------------------------------
# 5. Initialize .env (only if missing)
# ---------------------------------------------------------
Write-Step "5/5. Проверка конфигурации .env"
$EnvPath = Join-Path $ProjectRoot ".env"
$EnvExamplePath = Join-Path $ProjectRoot ".env.example"

if (Test-Path $EnvPath) {
    Write-Ok "Файл .env уже существует - оставлен без изменений"
} else {
    $envContent = if (Test-Path $EnvExamplePath) {
        Get-Content -Path $EnvExamplePath -Raw -Encoding UTF8
    } else {
        ""
    }
    $ModelStem = if ($ModelFilename) { [System.IO.Path]::GetFileNameWithoutExtension($ModelFilename) } else { "local-model" }
    $envContent = Set-EnvValue $envContent "LLM_BACKEND" "openai_compat"
    $envContent = Set-EnvValue $envContent "LLAMA_AUTOSTART" "true"
    $envContent = Set-EnvValue $envContent "LLAMA_SERVER_EXE" "$LlamaRel/llama-server.exe"
    $envContent = Set-EnvValue $envContent "LLAMA_MODELS_DIR" "$ModelsRel"
    $envContent = Set-EnvValue $envContent "LLAMA_PORT" "8080"
    $envContent = Set-EnvValue $envContent "MODEL_NAME" $ModelStem
    if ($envContent -match ":11434/v1") {
        $envContent = $envContent -replace ":11434/v1", ":8080/v1"
    }

    [System.IO.File]::WriteAllText($EnvPath, $envContent, (New-Object System.Text.UTF8Encoding($false)))
    Write-Ok "Создан .env с путями к .\$LlamaRel\llama-server.exe и .\$ModelsRel\"
}

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
Write-Host "  Готово! Приложение развёрнуто и готово к запуску." -ForegroundColor Green
Write-Host "  llama-server : .\$LlamaRel\llama-server.exe" -ForegroundColor Green
Write-Host "  Модели LLM   : .\$ModelsRel\" -ForegroundColor Green
Write-Host "  ComfyUI      : .\$ComfyRel\ (Qwen-Image 2.1 + Wan 2.2/2.1)" -ForegroundColor Green
Write-Host "  Запуск       : .\.venv\Scripts\python.exe run.py" -ForegroundColor Green
Write-Host "=====================================================" -ForegroundColor Green

if (-not $NoLaunch -and (Test-Path $VenvPython)) {
    Write-Host ""
    $ans = Read-Host "Запустить Lust & Love Master прямо сейчас? (Y/n)"
    if ($ans -eq "" -or $ans -match "^[YyДд]") {
        & $VenvPython (Join-Path $ProjectRoot "run.py")
    }
}
