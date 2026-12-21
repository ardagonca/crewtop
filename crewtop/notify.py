"""Tell the user when the crew needs them: a terminal bell everywhere, a toast on Windows."""
from __future__ import annotations

import os
import subprocess

# Title and text travel in environment variables, so agent names can never become PowerShell code.
_TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$text = $xml.GetElementsByTagName('text')
$text.Item(0).AppendChild($xml.CreateTextNode($env:CREWTOP_TITLE)) | Out-Null
$text.Item(1).AppendChild($xml.CreateTextNode($env:CREWTOP_BODY)) | Out-Null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def toast(title: str, body: str, run=subprocess.Popen) -> None:
    """Fire and forget; a missing or blocked notification must never disturb the app."""
    if os.name != "nt":
        return
    try:
        run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TOAST],
            env={**os.environ, "CREWTOP_TITLE": title, "CREWTOP_BODY": body},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass
