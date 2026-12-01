# Outside Cameras

A simple Windows program that shows all your security cameras live on one screen, 3 per row.
It can also show them on a **Smart TV** (or a phone) through the TV's web browser.

It works with camera **recorders (NVR)** and with **IP cameras** directly. It has been tested
on a Provision ISR recorder (NVR5-8200XN). Hikvision / HiLook and Dahua / Imou recorders use
standard addresses but have not been tested yet.

It is a **viewer only**: it does not record. Your recorder keeps doing that.

## Download

Get **OutsideCameras.exe** from the
[latest release](https://github.com/777BDVGP/OutsideCameras/releases/latest).
There is nothing to install: put the EXE in its own folder and double-click it.
Its settings are saved in `cameras.json` next to the EXE.

> **"Windows protected your PC"?** This is a free home-made program without a paid publisher
> certificate, so Windows warns about it. Click **More info**, then **Run anyway**.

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
* The **X** button hides it next to the clock; it keeps running so the cameras appear instantly.
  Right-click the camera icon next to the clock and choose **Exit** to close it completely.
* **View > Start with Windows** starts it hidden every time you log on.
* Start menu: right-click the EXE or its shortcut and choose **Pin to taskbar** for a one-click button.

## Watching on a Smart TV (or phone)

While the program runs on a PC, any TV, phone or tablet on the same Wi-Fi can watch:

1. In the program click **Show on TV...** - it shows the address, for example `http://192.168.1.129:8080`.
2. On the TV open the **Internet** (web browser) app, type that address, and bookmark it.
3. Click a camera (or press OK) for a big view; click again or press Back for all cameras.

The PC does the video work, so this works on any smart TV. If Windows asks about the firewall
the first time, allow **Private networks**. Tip: give the PC a fixed IP address in your router
so the TV bookmark keeps working. Anyone on your home Wi-Fi can open this page; it can be
switched off in **Settings** (TV view).

## Cameras without a recorder

Use **Add new** for each camera (name + IP address), fill in the camera's login, choose the
camera type (or **Find automatically**, which asks the camera itself via ONVIF) and click **Save**.

## Building it yourself

Needs Python 3 on Windows.

```
pip install -r requirements.txt
build.bat
```

The EXE appears in the `dist` folder. To run without building: `python src\camviewer.py`.

## Licence

[CC BY-NC 4.0](LICENSE) - free to use, share and change, not for selling. Made by Bennie Vermeulen.
