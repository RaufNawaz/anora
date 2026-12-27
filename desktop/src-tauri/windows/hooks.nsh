; Door B's uninstaller (PLAN_1_0 0.5, State and uninstall), included by Tauri's NSIS template
; (tauri.conf.json: bundle.windows.nsis.installerHooks). Tauri's uninstall page has one box, unticked by default,
; relabelled "Remove Anora's settings (never your projects)" (windows/English.nsh). Ticked, Tauri itself removes the
; webview's data, %APPDATA%\org.anora.desktop and %LOCALAPPDATA%\org.anora.desktop (WebView2's EBWebView, and the
; folder where a download waits for its save dialog); this hook removes Anora's settings first, while the sidecar is
; still installed: the sidecar's own remove (anora.userstate: the files Anora wrote in %APPDATA%\anora and the AI key in
; Windows Credential Manager), then the same file names by hand in case it could not run. Only those names: a file
; Anora did not write stays, and then so does the folder (RMDir without /r removes only an empty one), so a project
; folder is never touched. Not run on an update.

!macro NSIS_HOOK_PREUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    DetailPrint "Removing Anora's settings"
    nsExec::ExecToLog '"$INSTDIR\sidecar\python\python.exe" -I -X utf8 "$INSTDIR\sidecar\anora_sidecar.py" --remove-settings'
    Pop $0
    SetShellVarContext current
    !insertmacro AnoraRemoveWritten "$APPDATA\anora"
  ${EndIf}
!macroend

!macro AnoraRemoveWritten FOLDER
  Delete "${FOLDER}\ai.json"
  Delete "${FOLDER}\ai.tmp"
  Delete "${FOLDER}\ai_grants.json"
  Delete "${FOLDER}\ai_grants.tmp"
  Delete "${FOLDER}\user.json"
  Delete "${FOLDER}\user.json.*.tmp"
  Delete "${FOLDER}\recent.json"
  Delete "${FOLDER}\recent.json.*.tmp"
  Delete "${FOLDER}\settings.json"
  Delete "${FOLDER}\settings.json.*.tmp"
  Delete "${FOLDER}\network.json"
  Delete "${FOLDER}\network.tmp"
  Delete "${FOLDER}\network.json.*.tmp"
  Delete "${FOLDER}\logs\anora.log"
  Delete "${FOLDER}\logs\anora.log.1"
  Delete "${FOLDER}\logs\anora.log.2"
  Delete "${FOLDER}\logs\anora.log.3"
  Delete "${FOLDER}\logs\anora.log.4"
  Delete "${FOLDER}\logs\ledger.jsonl"
  Delete "${FOLDER}\logs\ledger.jsonl.1"
  RMDir "${FOLDER}\logs"
  RMDir "${FOLDER}"
!macroend
