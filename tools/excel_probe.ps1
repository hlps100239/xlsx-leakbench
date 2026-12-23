<#
.SYNOPSIS
Drive a NEW, invisible Microsoft Excel instance for XLSX-LeakBench (Windows + desktop Excel only).

Safety rules this script enforces:
  - It never attaches to a running Excel. If COM hands back an existing process, it stops.
  - Macros are force-disabled (AutomationSecurity = 3), and events and alerts are off.
  - Checked files are opened read-only, are not added to recent files, and are closed without saving.
  - Every path must resolve inside the project folder.
  - At exit it quits only the Excel process it started.

  -Mode build -OutDir DIR
      Writes two PivotTable workbooks to DIR:
        E01  the marker survives only in the saved (stale) pivot cache
        EC01 the same workbook, with no marker anywhere
  -Mode check -ListFile FILE -OutJson FILE -CopyDir DIR
      Opens each listed file read-only and records the result.
      For the LeakBench pivot workbooks it also runs Document Inspector (Inspect only, never Fix)
      and refreshes the pivot in memory. It saves copies to DIR so they can be verified.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('build', 'check')][string]$Mode,
    [string]$OutDir, [string]$ListFile, [string]$OutJson, [string]$CopyDir,
    [string]$ValuesFile = 'excel/values.json', [string]$PidFile = 'out/excel/excel.pid'
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
$M = [Type]::Missing
$PivotName = 'UnitsByRegion'
$Utf8 = New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -Namespace LeakBench -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr hWnd, out uint processId);'

function Resolve-ProjectPath([string]$p) {
    $full = [IO.Path]::GetFullPath((Join-Path $Root $p))
    if (-not $full.StartsWith($Root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'path resolves outside the project folder; refused'
    }
    return $full
}

$Marker = ((Get-Content -Raw -Encoding UTF8 (Resolve-ProjectPath $ValuesFile)) | ConvertFrom-Json).values[0].value

function Start-IsolatedExcel {
    $before = @(Get-Process EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $xl = New-Object -ComObject Excel.Application
    [uint32]$xp = 0
    [void][LeakBench.Win]::GetWindowThreadProcessId([IntPtr]$xl.Hwnd, [ref]$xp)
    if ($xp -eq 0 -or $before -contains [int]$xp) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($xl)
        throw 'COM did not start a new Excel process; refusing to drive an existing instance'
    }
    $pf = Resolve-ProjectPath $PidFile
    [void](New-Item -ItemType Directory -Force (Split-Path $pf))
    [IO.File]::WriteAllText($pf, "$xp")   # lets an operator stop exactly this process if a dialog ever blocks
    $xl.AutomationSecurity = 3            # msoAutomationSecurityForceDisable
    $xl.DisplayAlerts = $false
    $xl.EnableEvents = $false
    $xl.AskToUpdateLinks = $false
    $xl.ScreenUpdating = $false
    $xl.Visible = $false
    return [pscustomobject]@{ App = $xl; Pid = [int]$xp; Preexisting = $before.Count }
}

function Stop-IsolatedExcel($s) {
    try { foreach ($wb in @($s.App.Workbooks)) { $wb.Close($false) } } catch { }
    try { $s.App.Quit() } catch { }
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($s.App)
    [GC]::Collect(); [GC]::WaitForPendingFinalizers(); [GC]::Collect()
    $p = Get-Process -Id $s.Pid -ErrorAction SilentlyContinue
    if ($p -and -not $p.WaitForExit(30000)) { Stop-Process -Id $s.Pid -Force }   # only the process started above
}

function New-PivotWorkbook($xl, [string]$path, [string]$westNote, $overwriteWith) {
    $wb = $xl.Workbooks.Add()
    while ($wb.Worksheets.Count -gt 1) { $wb.Worksheets.Item($wb.Worksheets.Count).Delete() }
    $ws = $wb.Worksheets.Item(1)
    $ws.Name = 'Data'
    $rows = @(@('Region', 'Units', 'Note'), @('East', 37, 'Routine check'), @('West', 41, $westNote), @('North', 29, 'Routine check'))
    for ($r = 0; $r -lt $rows.Count; $r++) {
        for ($c = 0; $c -lt 3; $c++) {
            # PS 5.1's COM binder here only accepts strings for these setters; Excel parses "37" into the number 37
            $ws.Range([string]('ABC'[$c]) + ($r + 1)).Formula = [string]$rows[$r][$c]
        }
    }
    $sum = $wb.Worksheets.Add($M, $ws)
    $sum.Name = 'Summary'
    $pc = $wb.PivotCaches().Create(1, 'Data!R1C1:R4C3')                       # xlDatabase
    $pt = $pc.CreatePivotTable('Summary!R3C1', $PivotName)
    $pt.PivotFields('Region').Orientation = 1                                  # xlRowField
    [void]$pt.AddDataField($pt.PivotFields('Units'), 'Total Units', -4157)     # xlSum
    if ($overwriteWith) { $ws.Range('C3').Value2 = $overwriteWith }             # not refreshed: the cache keeps the old text
    $wb.RemovePersonalInformation = $true
    $wb.SaveAs($path, 51)                                                      # xlOpenXMLWorkbook
    $wb.Close($false)
}

function Get-NoteItems($pt) { @($pt.PivotFields('Note').PivotItems() | ForEach-Object { $_.Name }) }

function Test-Pivot($wb, $pt, $rec) {
    $rec.total_before_refresh = $pt.GetPivotData('Total Units').Value2
    $rec.marker_in_pivot_items_before_refresh = (Get-NoteItems $pt) -contains $Marker
    $rec.document_inspector = @(foreach ($di in $wb.DocumentInspectors) {
            $st = 0; $res = ''
            try { $di.Inspect([ref]$st, [ref]$res); [ordered]@{ name = $di.Name; status = [int]$st; results = "$res" } }
            catch { [ordered]@{ name = $di.Name; status = -1; results = 'Inspect call failed' } }
        })
    $copy = Resolve-ProjectPath $CopyDir
    $pt.PivotCache().Refresh()
    $rec.total_after_refresh = $pt.GetPivotData('Total Units').Value2
    $rec.marker_in_pivot_items_after_refresh = (Get-NoteItems $pt) -contains $Marker
    $wb.SaveCopyAs((Join-Path $copy ('refresh-default_' + $rec.file)))
    $pt.PivotCache().MissingItemsLimit = 0                                     # xlMissingItemsNone
    $pt.PivotCache().Refresh()
    $rec.marker_in_pivot_items_after_refresh_missing_none = (Get-NoteItems $pt) -contains $Marker
    $wb.SaveCopyAs((Join-Path $copy ('refresh-missing-none_' + $rec.file)))
}

function Test-Workbook($xl, [string]$full) {
    $rec = [ordered]@{ file = [IO.Path]::GetFileName($full); opened = $false }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $wb = $null
    $stage = 'open'
    try {
        # Open(Filename, UpdateLinks=0, ReadOnly, Format, Password, WriteResPassword, IgnoreReadOnlyRecommended,
        #      Origin, Delimiter, Editable, Notify=false, Converter, AddToMru=false)
        $wb = $xl.Workbooks.Open($full, 0, $true, $M, $M, $M, $true, $M, $M, $false, $false, $M, $false)
        $rec.opened = $true
        $stage = 'inspect'
        $rec.caption_says_repaired = [bool]($wb.Windows.Item(1).Caption -match 'Repaired')
        $rec.read_only = [bool]$wb.ReadOnly
        $rec.sheets = [int]$wb.Worksheets.Count
        $n = 0; $pt = $null
        foreach ($ws in $wb.Worksheets) { foreach ($p in $ws.PivotTables()) { $n++; if ($p.Name -eq $PivotName) { $pt = $p } } }
        $rec.pivot_tables = $n
        if ($pt) { $stage = 'pivot'; Test-Pivot $wb $pt $rec }
    } catch {
        $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }
        $rec.error = ('{0} at {1} (0x{2:X8})' -f $e.GetType().Name, $stage, $e.HResult)
    } finally {
        if ($wb) { try { $wb.Close($false) } catch { } }
        $rec.ms = [int]$sw.ElapsedMilliseconds
    }
    return $rec
}

function Test-PersonalStrings($xl, [string]$full) {
    # true if the Office user name, Windows user name or computer name occurs in any part (nothing is printed)
    $needles = @($xl.UserName, $env:USERNAME, $env:COMPUTERNAME) | Where-Object { $_ -and $_.Length -ge 3 }
    $z = [IO.Compression.ZipFile]::OpenRead($full)
    try {
        foreach ($e in $z.Entries) {
            $sr = New-Object IO.StreamReader($e.Open())
            $t = $sr.ReadToEnd(); $sr.Close()
            foreach ($n in $needles) { if ($t.IndexOf($n, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return $true } }
        }
    } finally { $z.Dispose() }
    return $false
}

$s = Start-IsolatedExcel
try {
    $info = [ordered]@{
        excel_version = "$($s.App.Version)"; excel_build = [int]$s.App.Build; operating_system = "$($s.App.OperatingSystem)"
        excel_file_version = (Get-Process -Id $s.Pid).MainModule.FileVersionInfo.FileVersion
        separate_process = $true; preexisting_excel_processes = $s.Preexisting
        automation_security = [int]$s.App.AutomationSecurity; display_alerts = [bool]$s.App.DisplayAlerts
        enable_events = [bool]$s.App.EnableEvents; visible = [bool]$s.App.Visible
    }
    if ($Mode -eq 'build') {
        $out = Resolve-ProjectPath $OutDir
        [void](New-Item -ItemType Directory -Force $out)
        New-PivotWorkbook $s.App (Join-Path $out 'E01_pivot_cache_marker.xlsx') $Marker 'Follow-up call'
        New-PivotWorkbook $s.App (Join-Path $out 'EC01_pivot_clean.xlsx') 'Follow-up call' $null
        $info.built = @('E01_pivot_cache_marker.xlsx', 'EC01_pivot_clean.xlsx')
        [IO.File]::WriteAllText((Join-Path $out 'build.json'), ($info | ConvertTo-Json -Depth 4), $Utf8)
    } else {
        [void](New-Item -ItemType Directory -Force (Resolve-ProjectPath $CopyDir))
        $list = @(Get-Content -Encoding UTF8 (Resolve-ProjectPath $ListFile) | Where-Object { $_ })
        $info.files = @(foreach ($f in $list) {
                $full = Resolve-ProjectPath $f
                $r = Test-Workbook $s.App $full
                $r.path = $f.Replace('\', '/')
                $r.personal_strings_found = Test-PersonalStrings $s.App $full
                [pscustomobject]$r
            })
        [IO.File]::WriteAllText((Resolve-ProjectPath $OutJson), ($info | ConvertTo-Json -Depth 6), $Utf8)
    }
    "excel $($info.excel_version) build $($info.excel_build): $Mode done"
} finally {
    Stop-IsolatedExcel $s
}
