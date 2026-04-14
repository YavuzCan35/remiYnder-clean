Option Explicit

Dim shell, fso, scriptDir, userProfile, projectEnvDir, projectPythonw, projectPython
Dim projectVenvDir, projectVenvPythonw, projectVenvPython
Dim condaPythonw, condaPython, appScript, command, qtPluginDir, qtPlatformDir
Dim venvQtPluginDir, venvQtPlatformDir, selfUpdateScript, updateCommand
Dim wmi, processes, processItem, lowerAppScript

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
userProfile = shell.ExpandEnvironmentStrings("%USERPROFILE%")
appScript = fso.BuildPath(scriptDir, "daily_productivity_app.py")
lowerAppScript = LCase(appScript)
projectEnvDir = fso.BuildPath(scriptDir, ".conda-env")
projectPythonw = fso.BuildPath(projectEnvDir, "pythonw.exe")
projectPython = fso.BuildPath(projectEnvDir, "python.exe")
projectVenvDir = fso.BuildPath(scriptDir, ".venv")
projectVenvPythonw = fso.BuildPath(projectVenvDir, "Scripts\pythonw.exe")
projectVenvPython = fso.BuildPath(projectVenvDir, "Scripts\python.exe")
condaPythonw = fso.BuildPath(userProfile & "\anaconda3", "pythonw.exe")
condaPython = fso.BuildPath(userProfile & "\anaconda3", "python.exe")
qtPluginDir = fso.BuildPath(projectEnvDir, "Lib\site-packages\PySide6\plugins")
qtPlatformDir = fso.BuildPath(qtPluginDir, "platforms")
venvQtPluginDir = fso.BuildPath(projectVenvDir, "Lib\site-packages\PySide6\plugins")
venvQtPlatformDir = fso.BuildPath(venvQtPluginDir, "platforms")
selfUpdateScript = fso.BuildPath(scriptDir, "self_update.ps1")
shell.Environment("PROCESS")("PYTHONNOUSERSITE") = "1"
If fso.FolderExists(qtPluginDir) And fso.FolderExists(qtPlatformDir) Then
    shell.Environment("PROCESS")("QT_PLUGIN_PATH") = qtPluginDir
    shell.Environment("PROCESS")("QT_QPA_PLATFORM_PLUGIN_PATH") = qtPlatformDir
ElseIf fso.FolderExists(venvQtPluginDir) And fso.FolderExists(venvQtPlatformDir) Then
    shell.Environment("PROCESS")("QT_PLUGIN_PATH") = venvQtPluginDir
    shell.Environment("PROCESS")("QT_QPA_PLATFORM_PLUGIN_PATH") = venvQtPlatformDir
End If

If shell.AppActivate("Nebula Mission Console") Then
    WScript.Quit 0
End If

If fso.FileExists(selfUpdateScript) Then
    updateCommand = "powershell -NoProfile -ExecutionPolicy Bypass -File """ & selfUpdateScript & """ -Quiet"
    shell.Run updateCommand, 0, True
End If

Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set processes = wmi.ExecQuery("Select * from Win32_Process Where Name='python.exe' Or Name='pythonw.exe'")
For Each processItem In processes
    If Not IsNull(processItem.CommandLine) Then
        If InStr(1, LCase(processItem.CommandLine), lowerAppScript, vbTextCompare) > 0 Then
            processItem.Terminate()
        End If
    End If
Next
WScript.Sleep 500

If fso.FileExists(projectPythonw) Then
    command = """" & projectPythonw & """ """ & appScript & """"
ElseIf fso.FileExists(projectPython) Then
    command = """" & projectPython & """ """ & appScript & """"
ElseIf fso.FileExists(projectVenvPythonw) Then
    command = """" & projectVenvPythonw & """ """ & appScript & """"
ElseIf fso.FileExists(projectVenvPython) Then
    command = """" & projectVenvPython & """ """ & appScript & """"
ElseIf fso.FileExists(condaPythonw) Then
    command = """" & condaPythonw & """ """ & appScript & """"
ElseIf fso.FileExists(condaPython) Then
    command = """" & condaPython & """ """ & appScript & """"
Else
    command = "pythonw """ & appScript & """"
End If

shell.CurrentDirectory = scriptDir
' pythonw already avoids a console window; use normal window style so the GUI itself is visible.
shell.Run command, 1, False
