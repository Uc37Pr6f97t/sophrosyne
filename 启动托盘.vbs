Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\MyProject\Ming\dsh-work\sophrosyne"
sh.Run """D:\Ming\python3_11_64\pythonw.exe"" ""src\tray_app.py""", 0, False
