# Share a Windows desktop

Use this guide when **Windows is the remote desktop**. To read a remote Linux app with Magnifier on your Windows PC, use the [quick start](../README.md#try-the-sample) instead.

The Windows PC supplies the picture through an existing VNC server and the text through Windows UI Automation. The Linux computer runs the launcher. A browser on either platform can view the session.

## Before you start

- Sign in at the Windows console. The reader must be in the active console session. A background SSH session or a separate Remote Desktop session cannot launch it for you.
- Configure your Windows VNC server to capture the **primary display** of that same session. These instructions assume it listens on Windows loopback port `5900`. Keep its usual authentication enabled.
- Use an existing Windows OpenSSH Server connection from Linux. The examples use `windows-pc` as the SSH alias. It must reach the signed-in user's account with a verified host key and key-based login. The SSH service starts the relay in session 0. The account's home folder should be its SSH starting directory.

## 1. Build on Linux

From the repository root, install the launcher and cross-compiler packages. A recent version of MinGW-w64 with UI Automation headers is required.

```sh
sudo apt install novnc python3-websockify openssh-client g++-mingw-w64-x86-64-posix
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes windows-pc whoami
./windows/build.sh build
```

Check that `whoami` reports the expected Windows user. The build produces `windows/build/reader.exe` and `windows/build/stream.exe`. Copy both to the same folder on Windows, `%USERPROFILE%\AccessibilityTree`.

## 2. Start the reader on Windows

In PowerShell on the signed-in desktop, run the following once per sign-in.

```powershell
Start-Process "$env:USERPROFILE\AccessibilityTree\reader.exe"
Get-Process reader
```

The reader runs in the background without a window. Leave it running. The launcher starts `stream.exe` over SSH on demand. The helpers communicate through a local named pipe.

## 3. Connect from Linux

In one Linux terminal, forward the Windows VNC port. Leave the command running. Change `5900` if your Windows VNC server uses a different port.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:5905:127.0.0.1:5900 windows-pc
```

In another Linux terminal, run this from the repository root.

```sh
/usr/bin/python3 demo/run.py --windows windows-pc --rfb-port 5905
```

Open **With accessibility** on the Linux computer or follow the [remote viewing steps](../README.md#2-open-the-viewer) from a different computer. The printed viewer port is separate from `5905`. Avoid opening the viewer inside the Windows desktop it captures.

Try a heading, a wrapped paragraph and a browser menu. If text is missing, check [troubleshooting](../TESTING.md#troubleshooting).

## 4. Stop

Use **Ctrl+C** in the launcher and tunnel terminals. End the `reader.exe` you started in Windows Task Manager when you finish. Your existing Windows VNC server keeps its own settings.
