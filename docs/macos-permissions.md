# macOS Permissions Guide

Because Maxse runs locally and automates apps or folders only when you ask, macOS may ask for permissions or show security prompts.

## Permissions table

| Permission | Needed for | System Settings path | Status in 0.2.0 |
| --- | --- | --- | --- |
| Automation (`System Events`, `Finder`) | Listing running apps, setting volume, notifications, moving items to Trash | **System Settings > Privacy & Security > Automation** | Active |
| Accessibility | Opt-in desktop mouse clicks and keyboard typing (`MAXSE_DESKTOP_CONTROL=1` or `/desktop on`) | **System Settings > Privacy & Security > Accessibility** | Active (opt-in) |
| Microphone | Push-to-talk (`/voice`) and hands-free live voice (`/voice live`) in chat and web UI, granted to your terminal or app | **System Settings > Privacy & Security > Microphone** | Active (opt-in via `maxse[voice]`) |
| Screen Recording | Opt-in in-memory screen capture for `describe_screen` (loopback vision models only; never sent to cloud providers) | **System Settings > Privacy & Security > Screen Recording** | Active (opt-in via `maxse[vision]`) |
| Full Disk Access | Reading protected locations (Mail database, Safari history, Time Machine) | **System Settings > Privacy & Security > Full Disk Access** | Optional (only if you grant protected data) |
| Input Monitoring | Global keyboard shortcuts on macOS | **System Settings > Privacy & Security > Input Monitoring** | Not yet built |

## Folder access prompts

The first time Maxse (or Terminal / Python running Maxse) reads or writes inside **Desktop**, **Documents**, or **Downloads**, macOS asks whether to allow access to that folder. Click **Allow** for folders you want Maxse to help with.

## Error `-1743` (Automation blocked)

If you see:

> macOS is blocking Maxse from controlling that app. Open System Settings > Privacy & Security > Automation, and turn on the app Maxse is trying to control.

Open **System Settings > Privacy & Security > Automation**, find **Maxse** (or your terminal / Python app when running from CLI), and enable the toggle for **System Events** or **Finder**.

## Opening the unsigned `Maxse.app`

In version `0.2.0`, `Maxse.app` / `Maxse.dmg` is unsigned and not notarized. Do **not** disable Gatekeeper globally. Instead, open the app cleanly with either method:

1. **Control-click > Open:** Drag `Maxse.app` to Applications, hold **Control**, click `Maxse.app`, choose **Open**, and click **Open** in the confirmation dialog.
2. **Open Anyway:** After a blocked launch attempt, open **System Settings > Privacy & Security**, scroll to the Security section, and click **Open Anyway** next to Maxse.
