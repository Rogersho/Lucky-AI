# A small chat window for tests. An old chat is open. Nothing is sent anywhere.
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object System.Windows.Forms.Form -Property @{Text = 'Lucky chat'; Width = 700; Height = 460; StartPosition = 'CenterScreen'; TopMost = $true }
$new = New-Object System.Windows.Forms.Button -Property @{Text = 'New chat'; Left = 12; Top = 12; Width = 150; Height = 34 }
$chats = New-Object System.Windows.Forms.ListBox -Property @{Left = 12; Top = 56; Width = 150; Height = 330; AccessibleName = 'Chats' }
[void]$chats.Items.Add('Holiday plans')
$log = New-Object System.Windows.Forms.TextBox -Property @{Left = 176; Top = 12; Width = 490; Height = 330; Multiline = $true; ReadOnly = $true; AccessibleName = 'Messages' }
$log.Text = "Holiday plans`r`nYou: Where should we go in August?`r`nAssistant: Zanzibar is lovely."
$box = New-Object System.Windows.Forms.TextBox -Property @{Left = 176; Top = 356; Width = 380; AccessibleName = 'Message' }
$send = New-Object System.Windows.Forms.Button -Property @{Text = 'Send'; Left = 570; Top = 352; Width = 96; Height = 32 }
$new.Add_Click({ [void]$chats.Items.Insert(0, 'New chat'); $chats.SelectedIndex = 0; $log.Text = 'New chat'; $box.Text = '' })
$send.Add_Click({ if ($box.Text) { $log.AppendText("`r`nYou: $($box.Text)"); $box.Text = '' } })
$f.Controls.AddRange(@($new, $chats, $log, $box, $send))
[void]$f.ShowDialog()
