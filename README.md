# Outside Cameras

A simple program for **Windows, Mac and Linux** that shows all your security cameras live on one screen, 3 per row.
It can also show them on a **Smart TV** (or a phone) through the TV's web browser.

It works with camera **recorders (NVR)** and with **IP cameras** directly. It has been tested
on a Provision ISR recorder (NVR5-8200XN). Hikvision / HiLook and Dahua / Imou recorders use
standard addresses but have not been tested yet.

It is a **viewer only**: it does not record. Your recorder keeps doing that.

## Download

From the [latest release](https://github.com/777BDVGP/OutsideCameras/releases/latest):

| Computer | File | How to start |
|---|---|---|
| **Windows** 10 / 11 | `OutsideCameras.exe` | Put it in its own folder and double-click it. Settings: `cameras.json` next to the EXE. |
| **Mac** (Apple M1 or newer) | `OutsideCameras-macOS.zip` | Double-click the zip, drag **OutsideCameras** into **Applications**. The first time: **right-click** it > **Open** > **Open**. Settings: `~/Library/Application Support/OutsideCameras`. |
| **Linux** (64-bit PC) | `OutsideCameras-Linux.tar.gz` | Unpack it, then double-click **OutsideCameras** (or run `./OutsideCameras`). Settings: `~/.config/OutsideCameras`. |

There is nothing to install.

> **"Windows protected your PC"?** This is a free home-made program without a paid publisher
> certificate, so Windows warns about it. Click **More info**, then **Run anyway**.
>
> **Mac: "cannot be opened because the developer cannot be verified"?** Same reason. Right-click
> the program > **Open** > **Open** (once). Newer macOS: **System Settings > Privacy & Security**,
> scroll down, **Open Anyway**. If the Mac asks to find devices on your local network, click **Allow**.
>
> The Mac and Linux versions are built and start-tested automatically, but have not yet been
> tried with real cameras. Reports are welcome.

## Setting up with a recorder (NVR) - the easy way

1. **On the recorder** (on its own screen, or by typing its IP address into a web browser):
   * Go to **Settings > Network > Port** and switch **RTSP** on (port **554**).
   * **Provision / TVT recorders:** on that same page set **Encryption type** to **Basic**.
     With the default (Digest) these recorders refuse the login from video programs.
   * Click **Apply** / **Save**. If the RTSP port still does not answer, restart the recorder.
2. **In Outside Cameras:** click **Settings / Cameras** > **Add NVR...**, type the recorder's
   IP address, username and password, and click **Search**.
   It finds the recorder type itself, checks channels 1 to 16 and adds every camera that gives
   a picture. If the password is wrong it stops after one try, so the recorder does not lock you out.
3. Rename the cameras if you like, put them in the order you want, and click **Save**.

Tip: the recorder's IP address is shown in your router's list of devices, or in the recorder's
own network settings.

## Using it

* **Drag** a camera onto another to swap their places.
* **Double-click** a camera for a big view; double-click again (or Esc) to go back.
* **F11** = full screen.
* **Windows:** the **X** button hides it next to the clock; it keeps running so the cameras appear
  instantly. Right-click the camera icon next to the clock and choose **Exit** to close it completely.
* **Mac / Linux:** the **X** button minimises it (the TV page keeps working). **View > Exit program** closes it.
* **View > Start with Windows / macOS / Linux** starts it every time you log on.
* Windows Start menu: right-click the EXE or its shortcut and choose **Pin to taskbar** for a
  one-click button. Mac: right-click its Dock icon > **Options** > **Keep in Dock**.

## Watching on a Smart TV (or phone)

While the program runs on a computer, any TV, phone or tablet on the same Wi-Fi can watch:

1. In the program click **Show on TV...** - it shows the address, for example `http://192.168.1.129:8080`.
2. On the TV open the **Internet** (web browser) app, type that address, and bookmark it.
3. Click a camera (or press OK) for a big view; click again or press Back for all cameras.

The PC does the video work, so this works on any smart TV. If the computer asks about the firewall
the first time, allow it (Windows: **Private networks**). Tip: give the PC a fixed IP address in your router
so the TV bookmark keeps working. Anyone on your home Wi-Fi can open this page; it can be
switched off in **Settings** (TV view).

## Cameras without a recorder

Use **Add new** for each camera (name + IP address), fill in the camera's login, choose the
camera type (or **Find automatically**, which asks the camera itself via ONVIF) and click **Save**.

## Building it yourself

Needs Python 3.

```
pip install -r requirements.txt
build.bat            (Windows)
```

The EXE appears in the `dist` folder. To run without building: `python src/camviewer.py`.
The Mac and Linux versions are built by GitHub Actions (`.github/workflows/build.yml`) for every
version tag; the same PyInstaller commands work on those systems by hand.

## Licence

[CC BY-NC 4.0](LICENSE) - free to use, share and change, not for selling. Made by Bennie Vermeulen.
