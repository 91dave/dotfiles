[CmdletBinding()]
param(
    [string]$OrgRepo = (Join-Path $env:USERPROFILE 'repos\docs-claude-helpers'),
    [string]$ClaudeHome = (Join-Path $env:USERPROFILE '.claude'),
    [switch]$LoadOnly
)

# Windows port of sync-agents.sh for Claude Code only: copies rather than links, so re-run after pulling either repo.

$ErrorActionPreference = 'Stop'
$ScriptDir = $PSScriptRoot
$Template = Join-Path $ScriptDir 'template.md'
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$MaxDescChars = 1024
$ManifestName = '.sync-agents-windows'
$SkipSkills = @('resume-pi-work')

function New-SectionRule([string]$Heading, [string[]]$Swap) {
    [pscustomobject]@{ Heading = $Heading; Swap = $Swap }
}

function Resolve-Ref([string]$BaseDir, [string]$Ref) {
    $path = Join-Path $BaseDir $Ref
    $orgPath = Join-Path $OrgRepo $Ref
    if (-not (Test-Path -LiteralPath $path -PathType Leaf) -and (Test-Path -LiteralPath $orgPath -PathType Leaf)) { $path = $orgPath }
    $path
}

function Read-Lines([string]$Path) {
    $text = [IO.File]::ReadAllText($Path, $Utf8)
    if ($text -eq '') { return ,([string[]]@()) }
    $lines = $text -split "`r?`n"
    if ($text.EndsWith("`n")) { $lines = $lines[0..($lines.Count - 2)] }
    return ,([string[]]$lines)
}

function Get-SwapRule([string]$Heading, [string]$BaseDir, [string]$Ref, [string[]]$Visited) {
    $path = Resolve-Ref $BaseDir $Ref
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $null }
    $lines = Expand-File $path $Visited
    $last = $lines.Count - 1
    while ($last -ge 0 -and $lines[$last] -eq '') { $last-- }
    if ($last -lt 0) { return New-SectionRule $Heading $null }
    New-SectionRule $Heading $lines[0..$last]
}

function Edit-Sections([string[]]$Lines, [object[]]$Rules) {
    if (-not $Rules -or $Rules.Count -eq 0) { return ,$Lines }
    $out = New-Object System.Collections.Generic.List[string]
    $skipping = $false
    $skipLevel = 0
    $inFence = $false
    foreach ($line in $Lines) {
        $clean = $line.TrimEnd("`r")
        if ($clean -cmatch '^\s*(```|~~~)') {
            $inFence = -not $inFence
        } elseif (-not $inFence -and $clean -cmatch '^(#{1,6})\s') {
            $level = $Matches[1].Length
            if ($skipping -and $level -le $skipLevel) { $skipping = $false }
            if (-not $skipping) {
                foreach ($rule in $Rules) {
                    if ($clean -ceq $rule.Heading) {
                        if ($rule.Swap -and ($rule.Swap -join '') -ne '') {
                            $out.AddRange([string[]]$rule.Swap)
                            $out.Add('')
                        }
                        $skipping = $true
                        $skipLevel = $level
                        break
                    }
                }
            }
        }
        if (-not $skipping) { $out.Add($line) }
    }
    return ,$out.ToArray()
}

function Expand-File([string]$File, [string[]]$Visited = @()) {
    $real = [IO.Path]::GetFullPath($File)
    if ($Visited -contains $real) {
        return ,([string[]]@("<!-- WARNING: circular include detected for $(Split-Path $File -Leaf), skipping -->"))
    }
    $Visited = @($Visited) + $real
    $baseDir = Split-Path $File -Parent
    $out = New-Object System.Collections.Generic.List[string]

    foreach ($line in (Read-Lines $File)) {
        if ($line -cmatch '^\s*@([A-Za-z0-9_/.:-]+\.md)(.*)?$') {
            $ref = $Matches[1]
            $parse = [string]$Matches[2]
            $refPath = Resolve-Ref $baseDir $ref
            $rules = @()
            while ($true) {
                if ($parse -cmatch '^\s*--exclude\s+"([^"]*)"(.*)') {
                    $rules += New-SectionRule $Matches[1] $null
                    $parse = $Matches[2]
                } elseif ($parse -cmatch '^\s*--swap\s+"([^"]*)"\s+(\S+)(.*)') {
                    $heading = $Matches[1]
                    $swapRef = $Matches[2]
                    $parse = $Matches[3]
                    $swapRule = Get-SwapRule $heading $baseDir $swapRef $Visited
                    if ($swapRule) { $rules += $swapRule } else { $out.Add("<!-- WARNING: $swapRef not found, section kept -->") }
                } else {
                    break
                }
            }
            if (Test-Path -LiteralPath $refPath -PathType Leaf) {
                $out.AddRange([string[]](Edit-Sections (Expand-File $refPath $Visited) $rules))
            } else {
                $out.Add("<!-- WARNING: $ref not found, skipping -->")
                $out.Add($line)
            }
        } else {
            $out.Add($line)
        }
    }
    return ,$out.ToArray()
}

function Get-WindowsRules {
    $win = Join-Path $ScriptDir 'windows'
    $pathHeading = '## WSL ' + [char]0x2194 + ' Windows Path Handling for `.exe` Commands'
    @(
        New-SectionRule '### Web CLI (`web`)' $null
        New-SectionRule $pathHeading $null
        New-SectionRule '## Capturing Output From Long-Running Commands' $null
        Get-SwapRule '## Environment' $win 'environment.md' @()
        Get-SwapRule '### Windows Browser' $win 'browser.md' @()
        Get-SwapRule '### Repos (`repos`)' $win 'repos.md' @()
        Get-SwapRule '## Looking Up Source for Third-Party / NuGet / Internal Package Code' $win 'pkg.md' @()
    )
}

function Build-ClaudeMd([string]$Harness, [string]$OutFile, [object[]]$Rules) {
    New-Item -ItemType Directory -Force (Split-Path $OutFile -Parent) | Out-Null
    $previous = $null
    if (Test-Path -LiteralPath $OutFile) { $previous = (Read-Lines $OutFile).Count }

    $body = Edit-Sections (Expand-File $Template @()) $Rules
    $lines = @(
        '<!-- AUTO-GENERATED by sync-agents.ps1 - do not edit directly -->'
        '<!-- Edit dotfiles/agents/template.md, dotfiles/agents/windows/ or docs-claude-helpers/CLAUDE-template.md instead -->'
        ''
    ) + $body
    $text = (($lines | ForEach-Object { $_.TrimEnd("`r") }) -join "`n") + "`n"
    $text = $text.Replace('{{HARNESS}}', $Harness)
    [IO.File]::WriteAllText($OutFile, $text, $Utf8)

    $count = (Read-Lines $OutFile).Count
    if ($null -eq $previous) { "Built $OutFile ($count lines, new)" }
    elseif ($count -ne $previous) { "Built $OutFile ($count lines, was $previous)" }
    else { "Built $OutFile ($count lines)" }
}

function Limit-SkillDescription([string]$SkillDir) {
    $skillMd = Join-Path $SkillDir 'SKILL.md'
    if (-not (Test-Path -LiteralPath $skillMd -PathType Leaf)) { return }
    $text = [IO.File]::ReadAllText($skillMd, $Utf8).Replace("`r`n", "`n")
    $m = [regex]::Match($text, '^(---\n)(.*?\n)(---\n?)(.*)$', 'Singleline')
    if (-not $m.Success) { return }

    $fmText = $m.Groups[2].Value
    $fm = New-Object System.Collections.Generic.List[string]
    $fm.AddRange([string[]]($fmText.Substring(0, $fmText.Length - 1) -split "`n"))

    for ($i = 0; $i -lt $fm.Count; $i++) {
        if ($fm[$i] -cnotmatch '^description:\s*(.*)$') { continue }
        $val = $Matches[1].Trim()
        if ($val -cmatch '^[>|][+-]?$') {
            $j = $i + 1
            $buf = @()
            while ($j -lt $fm.Count -and ($fm[$j].Trim() -eq '' -or $fm[$j].StartsWith(' ') -or $fm[$j].StartsWith("`t"))) {
                $buf += $fm[$j].Trim()
                $j++
            }
            $desc = ($buf | Where-Object { $_ }) -join ' '
        } else {
            $j = $i + 1
            $desc = $val.Trim('"').Trim("'")
        }
        if ($desc.Length -le $MaxDescChars) { return }

        $truncated = $desc.Substring(0, $MaxDescChars).TrimEnd()
        $fm.RemoveRange($i, $j - $i)
        $fm.InsertRange($i, [string[]]@('description: |-', ('  ' + $truncated)))
        $newText = $m.Groups[1].Value + ($fm -join "`n") + "`n" + $m.Groups[3].Value + $m.Groups[4].Value
        [IO.File]::WriteAllText($skillMd, $newText, $Utf8)
        "  truncated description for $(Split-Path $SkillDir -Leaf) ($($desc.Length) -> $($truncated.Length) chars)"
        return
    }
}

function Remove-ManifestEntries([string]$Dir) {
    $manifest = Join-Path $Dir $ManifestName
    if (-not (Test-Path -LiteralPath $manifest)) { return }
    foreach ($name in [IO.File]::ReadAllLines($manifest, $Utf8)) {
        if (-not $name -or $name -match '[\\/]' -or $name.StartsWith('.')) { continue }
        $path = Join-Path $Dir $name
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    }
}

function Copy-Skills([string]$Dir) {
    New-Item -ItemType Directory -Force $Dir | Out-Null
    Remove-ManifestEntries $Dir
    $names = New-Object System.Collections.Generic.List[string]
    foreach ($src in @((Join-Path $OrgRepo 'skills'), (Join-Path $ScriptDir 'skills'))) {
        if (-not (Test-Path -LiteralPath $src -PathType Container)) { continue }
        foreach ($skill in Get-ChildItem -LiteralPath $src -Directory) {
            if ($SkipSkills -contains $skill.Name) { continue }
            $dest = Join-Path $Dir $skill.Name
            if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
            Copy-Item -LiteralPath $skill.FullName -Destination $dest -Recurse -Force
            Limit-SkillDescription $dest
            if (-not $names.Contains($skill.Name)) { $names.Add($skill.Name) }
        }
    }
    [IO.File]::WriteAllLines((Join-Path $Dir $ManifestName), $names.ToArray(), $Utf8)
    "Copied skills into $Dir ($($names.Count) skills)"
}

function Copy-Rules([string]$Dest) {
    $src = Join-Path $OrgRepo 'rules'
    if (-not (Test-Path -LiteralPath $src -PathType Container)) { return }
    $marker = Join-Path $Dest $ManifestName
    if ((Test-Path -LiteralPath $Dest) -and -not (Test-Path -LiteralPath $marker)) {
        Write-Warning "Skipping rules: $Dest exists and was not created by this script. Rename it aside and re-run."
        return
    }
    if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Recurse -Force }
    Copy-Item -LiteralPath $src -Destination $Dest -Recurse -Force
    [IO.File]::WriteAllText($marker, "Copied from $src by sync-agents.ps1. Re-run it to update.`n", $Utf8)
    "Copied rules into $Dest ($((Get-ChildItem -LiteralPath $Dest -Filter *.md).Count) files)"
}

if ($LoadOnly) { return }

if (-not (Test-Path -LiteralPath $OrgRepo -PathType Container)) { throw "docs-claude-helpers not found at $OrgRepo (pass -OrgRepo)" }

Build-ClaudeMd 'Claude Code' (Join-Path $ClaudeHome 'CLAUDE.md') (Get-WindowsRules)
Copy-Rules (Join-Path $ClaudeHome 'rules')
Copy-Skills (Join-Path $ClaudeHome 'skills')
