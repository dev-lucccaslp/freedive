# The clickable controls of one window, for "mostra os números" (numbered.py).
# Windows' own UI Automation; reads names and places only, never values, and
# skips password fields. Prints JSON: [{"name", "role", "x", "y", "w", "h"}].
param([Parameter(Mandatory = $true)] [long] $Hwnd, [int] $Max = 48, [int] $BudgetMs = 1500)
$ErrorActionPreference = "Stop"
# Physical pixels on every monitor, like the app and SendInput (else Windows
# scales them by the main monitor's zoom).
Add-Type -Namespace FD -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(System.IntPtr v);'
[void][FD.Dpi]::SetProcessDpiAwarenessContext([System.IntPtr](-4))
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$C = [System.Windows.Automation.ControlType]
$wanted = @($C::Button, $C::Hyperlink, $C::MenuItem, $C::TabItem, $C::CheckBox, $C::RadioButton, $C::ListItem,
            $C::SplitButton, $C::ComboBox, $C::Edit, $C::TreeItem, $C::DataItem)
$root = $A::FromHandle([IntPtr]$Hwnd)
$win = $root.Current.BoundingRectangle
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$out = New-Object System.Collections.Generic.List[object]
$stack = New-Object System.Collections.Generic.Stack[object]
$stack.Push($root)
while ($stack.Count -gt 0 -and $out.Count -lt 400 -and $sw.ElapsedMilliseconds -lt $BudgetMs) {
  $e = $stack.Pop()
  try {
    $cur = $e.Current
    if ($cur.IsPassword) { continue }  # never anything about a password field
    if ($cur.IsOffscreen -and $e -ne $root) { continue }
    $r = $cur.BoundingRectangle
    if ($e -ne $root -and ($wanted -contains $cur.ControlType) -and $cur.IsEnabled -and -not $r.IsEmpty -and
        $r.Width -ge 6 -and $r.Height -ge 6 -and $r.Left -ge $win.Left - 2 -and $r.Top -ge $win.Top - 2 -and
        $r.Right -le $win.Right + 2 -and $r.Bottom -le $win.Bottom + 2) {
      $name = ($cur.Name -replace '\s+', ' ').Trim()
      if ($name.Length -gt 60) { $name = $name.Substring(0, 60) }
      $out.Add([ordered]@{ name = $name; role = $cur.ControlType.ProgrammaticName.Replace("ControlType.", "");
                           x = [int]$r.Left; y = [int]$r.Top; w = [int]$r.Width; h = [int]$r.Height })
    }
    $kids = New-Object System.Collections.Generic.List[object]
    $k = $walker.GetFirstChild($e)
    while ($k -ne $null) { $kids.Add($k); $k = $walker.GetNextSibling($k) }
    for ($i = $kids.Count - 1; $i -ge 0; $i--) { $stack.Push($kids[$i]) }
  } catch { continue }
}
ConvertTo-Json -Compress -InputObject @($out.ToArray())
