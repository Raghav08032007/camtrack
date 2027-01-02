# Connect your cameras to CamTrack

This guide is for shop owners. It works for one camera or a full recorder (DVR or NVR), of any common brand.

CamTrack watches the cameras you already have and sends you an alert with a photo when something needs a look.

## Before you start

You need:

- **A Windows PC in the shop** that stays on while CamTrack is watching. Turn off sleep in Windows settings.
- **The same network.** The PC and the cameras or recorder must be connected to the same router.
- **The login of the camera or recorder itself.** This is not your Hik-Connect, Tapo or other app login. If someone
  installed the cameras for you, ask them for it.
- **Your phone or PC** with CamTrack open in the browser.

Best is a separate login on the recorder that can only watch live video. Ask your installer to add one for CamTrack.

### Prepare your camera, by brand

Look for these settings in the camera's app or in the recorder's menu. Names differ a little between models.

| Brand | What to do first |
| :--- | :--- |
| Hikvision | Turn on RTSP (often under Network → Advanced → Integration Protocol) |
| Dahua, CP Plus | Check that RTSP is on, in the recorder's network settings |
| TP-Link Tapo | In the Tapo app: camera settings → Advanced Settings → Camera Account. Make a username and password there |
| Reolink, Axis, Uniview, Ezviz | Turn on RTSP or ONVIF in the camera's network settings |
| Other brands | Turn on ONVIF or RTSP, if the camera has it |

**These may not work:** battery cameras, and cameras that show video only inside their own app. Many of them do not give
video to other programs. See "Old recorder" below for recorders without network video.

## Step 1. Create your account

Open CamTrack, choose **Create an account** and fill in your shop's details. If CamTrack asks for a code, look in your
email.

## Step 2. Get your pairing code

1. Go to **Cameras & Sites** and press **Add camera**.
2. Choose your shop and press **Next**.
3. Press **Show pairing code**. The code works once, for 15 minutes.

Keep this page open.

## Step 3. Set up the shop PC

1. On the shop PC, open the same page and press **Download CamTrack for Windows**. If there is no such button, ask the
   person who gave you CamTrack for the setup file.
2. Open the downloaded file, type the pairing code and press **Connect**.
3. Your CamTrack page now says **Box connected**. "Box" means your shop PC. Press **Next**.

CamTrack then starts by itself each time you sign in to that PC.

If Windows shows a warning about the file, do not go on unless you downloaded it from your own CamTrack page.

## Step 4. Find your cameras

1. Press **Scan network** and wait about 10 seconds.
2. Your cameras and recorder appear in a list. Keep the ones you want ticked and press **Next**.

Not in the list? Open **Add by IP address** and type the camera's address. You can find it in the camera's app, under
device information.

## Step 5. Type the camera login

1. Type the username and password of the camera or recorder.
2. Press **Check cameras**. You see a picture from each camera that works.
3. If one device has another password, tick **different login** next to it.

CamTrack tries a password only once, so that your recorder does not lock you out. Never send your camera password to
anyone in a chat, not even to CamTrack support.

## Step 6. Name them and test

1. Give each camera a clear name, such as Counter, Door or Kitchen. Untick the ones you do not need.
2. Press **Add cameras**.
3. Press **Send test alert**, then **Finish**.

Your cameras show as **Working** within about a minute. Open **Live** to watch them.

## Step 7. Choose where alerts go

Go to **Settings** and set up Telegram, email or alerts in your browser. Then send yourself a test from there.

## Step 8. Tell CamTrack what to watch

1. In **Cameras & Sites**, press **Zone Editor** on a camera, draw the area that matters, such as the counter or the
   queue, and press **Save Zone**.
2. In **Rules**, press **New rule** and choose what you want to hear about.

CamTrack can tell you about:

- someone in an area you marked, or movement after closing time
- how many times people cross a line, such as your door
- a long queue, or someone waiting too long
- a counter with nobody at it
- vehicles at a gate
- a camera that is dark, blurred, blocked, moved or not working

Start with one or two rules. When an alert comes, mark it right or wrong, so you can see which rules are worth keeping.

## Good to know

- **CamTrack can miss things and can be wrong.** Use it as a helper. It does not replace a guard, a burglar alarm or a
  fire alarm.
- **Tell people about the cameras.** In **Settings → Signage and staff notice** you can print a sign for customers and a
  notice for staff.
- **CamTrack does not recognise faces** or say who a person is.
- **Recordings stay on your shop PC.** Alert photos and short clips are sent to CamTrack, and live video only while you
  watch it.

## Update CamTrack on the shop PC

1. Get a new pairing code: **Cameras & Sites → Add camera**, choose the same shop, then **Show pairing code**.
2. On the same shop PC, signed in to Windows as the same user, open the new setup file. Do not uninstall first.
3. Type the code and press **Connect**.

Your cameras, rules and recordings stay as they are. The cameras stop for a few seconds during the update.

## If something does not work

| What you see | What to do |
| :--- | :--- |
| "Waiting for the box to connect" does not change | Check the shop PC's internet. Get a new code if 15 minutes have passed |
| No cameras found | Connect the PC to the same router as the cameras. Avoid guest Wi-Fi. Turn off "AP isolation" in the router if it is on |
| It works in the Hik-Connect or Tapo app, but not here | Those apps use the internet. CamTrack needs the PC to be on the cameras' own network |
| Username or password rejected | Use the login of the camera or recorder, not of the app. Wait a few minutes before trying again |
| The camera did not answer | Check its power and cable, and that RTSP is on |
| The stream opened but no video arrived | Set the camera's video to H.264 |
| Cameras went offline later | Check that the shop PC is on, awake and signed in |

## Old recorder without network video

You can use the picture from its screen instead. Connect the recorder's HDMI output to a USB capture stick on the shop
PC, and let it show 4, 9 or 16 equal pictures. In Step 4 open **Add by IP address** and fill in
**USB camera or HDMI capture stick**. Each camera has less detail this way.
