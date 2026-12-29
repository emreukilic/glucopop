# Changelog

## 1.0.0
- **The curve.** The window shows the last three hours under the value. Clicking it opens a larger one with 3, 6, 12 or 24 hours, a value under the pointer, and a summary: average, lowest, highest and time in range. The past comes from the sensor's own service where it keeps one; the last 24 hours are also kept on this computer (`%APPDATA%\GlucoPop\history.json`), so the curve is there right after a restart.
- **Alerts:** a fast rise or fall, separate limits for the night, and a snooze in the menu. A snooze never silences an urgent low.
- **A new look**, the same as the phone app's: colours, grouped settings, light, dark or the system's. The **Wizard and Hero** themes, with their scenes. An urgent low has neither costume nor scene.
- **German, Spanish and Azerbaijani**, next to Turkish and English.
- New source, in beta: **Eversense** (E3, 365) through an Eversense NOW follower account.
- A value past what the sensor can measure is shown as ">400" or "<40" rather than as a number.
- Dexcom: accounts in Japan, newer accounts whose sign-in answers in another shape, and a clear message when Dexcom refuses the right password until it is changed.
- Medtrum: an ended session is recovered from in every form EasyView reports it, and another device holding the account's one session is no longer reported as a wrong password.
- Libre: with several people followed, a row stays with the same person when the list changes, and is never guessed.
- Nightscout: an address pasted with a token or from a page works; arrows from a Medtronic bridge are no longer a step too steep.
- Clicking the window opens the curve; the service's website is in the menu.
- Fix: a request still running when settings were saved could take the program down with it.
- Fix: the window could end up on the wrong screen, or off it, after a monitor was unplugged.
- The licence covers the code only. The drawings in `glucopop/art` are © Emre Kılıç.
- Build: the installer takes its version from the app, and the portable zip is published again.

## 0.3.0 – 2026-09-24
- New source, in beta: **Medtronic CareLink** (MiniMed 780G / 770G, Simplera), for the person's own account or a care partner's. There is no password to type into GlucoPop: Medtronic's own sign-in page opens in a GlucoPop window (an embedded browser with an off-the-record profile), and what is kept afterwards is the session Medtronic hands back, in the Windows Credential Manager like every other secret. A care partner who follows more than one person picks whom each row shows. Readings come with their true time (CareLink writes the patient's wall clock as if it were UTC; the offset is recovered from the message itself), Medtronic's arrows mapped to the usual ones, and Medtronic's own reason when there is no value (sensor warming up, pump and phone disconnected, Bluetooth off).
- A Medtronic sign-in is saved only once a person who uses it is saved: a sign-in window closed with Cancel leaves nothing in the Credential Manager, and a sign-in goes when the last person using it is removed or moved to another account.
- The Windows build is now a folder (GlucoPop.exe beside `_internal\`) instead of a single exe: the embedded browser is large, and a one-file build would unpack all of it on every start. The installer takes care of the switch; the portable version is now a zip (unzip, run GlucoPop.exe).
- Fix: on a fresh install the list of people was the module's own default list, shared by every settings object made afterwards.
- Build: the version is written in one place (`glucopop/config.py`); the exe's version resource and the installer take it from there. The exe's properties said 0.1.4 until now.

## 0.2.1 – 2026-09-19
- Fix: a sensor still warming up is reported by Medtrum as a glucose of 0, not as no reading. Zero is below every low threshold, so GlucoPop showed 0 on the widget and classified it as an urgent low — a hypo alert, repeating on the fast five-minute schedule, for a sensor that had not started yet. Readings outside a plausible range (and readings with an implausible timestamp) are now treated as no reading at all, on every source. Found on a real sensor change.
- Fix: an urgent low no longer stops being urgent the moment it goes stale. Staleness used to be decided before the glucose thresholds, so a dangerous low that was a minute past the stale limit lost its urgency and dropped to the slow repeat. It now keeps priority until twice the stale threshold, after which the staleness alert — the right one for a sensor that has actually stopped — takes over.
- Internal: a helper that guessed mmol/L vs mg/dL from the size of the number no longer does. A genuine severe hypo in mg/dL is small enough to be mistaken for mmol/L and multiplied by 18.
- Internal: the alert logic moved out of `core` into `alerts`, so it no longer sits behind a Qt import. `core` had described itself as Qt-agnostic logic for a while; the part of this app where a mistake is dangerous was the part no test could reach. It has 15 tests now.

## 0.1.4 – 2026-09-16
- Corporate networks: use the Windows certificate store (truststore) so TLS-inspection proxies no longer cause SSL errors; clearer SSL error message.

## 0.1.3 – 2026-09-15
- Fix: tray menu showed only "Hide widget" (menu actions were garbage-collected). All items are back.
- Medtrum EasyView verified with a real account.

## 0.1.2 – 2026-09-15
- Installer now terminates a running GlucoPop and overwrites it (in-place upgrade), installs per-user (no admin).
- In-app update check (every 6 h) with one-click silent install from GitHub Releases.
- "Sign out (forget account)" tray action.

## 0.1.1 – 2026-09-15
- First public release (installer + portable exe).
- Medtrum: browser-like request headers, longer timeout.
- Offline adapter tests run in CI.

## 0.1.0 – 2026-09-15
- First release: Dexcom Share, LibreLinkUp, Medtrum EasyView (patient + EasyFollow), Nightscout / xDrip+ web service.
- Setup wizard (TR/EN), always-on-top widget, tray icon with live value, notifications (low / urgent low / high / stale), autostart.
