# A small window to test on, so no app of the user is touched.
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$f = New-Object System.Windows.Forms.Form -Property @{Text = 'Lucky test form'; Width = 520; Height = 380; StartPosition = 'CenterScreen'; TopMost = $true }
$y = 20
foreach ($n in 'Name', 'Password') {
    $l = New-Object System.Windows.Forms.Label -Property @{Text = $n; Left = 20; Top = $y; Width = 90 }
    $t = New-Object System.Windows.Forms.TextBox -Property @{Left = 120; Top = $y; Width = 300; AccessibleName = $n }
    if ($n -eq 'Password') { $t.UseSystemPasswordChar = $true }
    $f.Controls.Add($l); $f.Controls.Add($t); $y += 45
}
$out = New-Object System.Windows.Forms.Label -Property @{Left = 20; Top = 180; Width = 440 }
$i = 20
foreach ($n in 'Greet', 'Send', 'Delete all') {
    $b = New-Object System.Windows.Forms.Button -Property @{Text = $n; Left = $i; Top = 120; Width = 100; Height = 36 }
    $b.Add_Click({ param($s) $out.Text = "$($s.Text) pressed for $($f.Controls[1].Text)" })
    $f.Controls.Add($b); $i += 120
}
$f.Controls.Add($out)
if ($args[0]) { $f.Text = $args[0] }
[void]$f.ShowDialog()
