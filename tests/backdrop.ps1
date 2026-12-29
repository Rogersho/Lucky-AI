# A plain page behind the test windows, so nothing of the user's screen is photographed.
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object System.Windows.Forms.Form -Property @{Text = 'Backdrop'; FormBorderStyle = 'None'; WindowState = 'Maximized'; BackColor = 'SteelBlue' }
[void]$f.ShowDialog()
