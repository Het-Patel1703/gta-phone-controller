# GTA Phone Controller

Use your phone as a touch controller for GTA V on a Windows PC, with a Free Fire / PUBG-style on-screen layout: a floating joystick, camera-look touchpad, fire/aim/jump buttons, a weapon wheel, and separate layouts for on foot, cars/bikes/boats, aircraft, parachute, submersible and the in-game phone.

The PC runs a small Python server. Your phone opens a web page (same Wi-Fi) and sends touches over a WebSocket.

[Compare input modes](#modes) · [Set up the controller](#setup) · [Customise the layout](#customising) · [Troubleshoot](#troubleshooting)

## Screenshots

Landscape touch UI (shown in keyboard/mouse mode; gamepad mode hides buttons that don't exist on an Xbox pad).

**On foot**

![On foot layout](docs/screenshots/on-foot.jpg)

**Car / bike / boat**

![Car layout](docs/screenshots/car.jpg)

**Aircraft**

![Aircraft layout](docs/screenshots/aircraft.jpg)

**In-game phone**

![Phone layout](docs/screenshots/phone.jpg)

## Modes

| Mode | Command | How the game sees it |
|------|---------|----------------------|
| **Gamepad** (recommended) | `python gta_phone_controller.py --gamepad` | A virtual Xbox 360 controller |
| Keyboard + mouse | `python gta_phone_controller.py` | Injected keys/mouse (some games ignore this) |
| Test | add `--test` | Nothing is sent; events print in the terminal |

## Setup

```powershell
python -m pip install aiohttp qrcode
python -m pip install vgamepad     # gamepad mode: installs the ViGEmBus virtual-controller driver
```

Run it, then scan the QR code (or open the printed URL) on your phone and rotate to landscape. Click into the GTA window so it has focus.

Options: `--port 8765`, `--sens 1.6` (look sensitivity), `--token <text>` (fixed access token; random per run by default).

## Customising

Everything is at the top of `gta_phone_controller.py`:

- `BINDINGS` – keyboard/mouse mapping (matches GTA V's key settings)
- `PAD_BINDINGS` – Xbox button mapping (GTA V PC can't rebind pad buttons; check Settings → Controls)
- `LAYOUTS` – button positions and sizes (`x`, `y` in % of the screen, `s` = size)

## Troubleshooting

- GTA only reads the controller when its window is focused.
- If GTA was open before the script started, restart GTA.
- `python -I xinput_check.py` prints the live state of the virtual controller while you touch the phone.
- Windows only. Anyone on your network with the URL token can control your PC, so use it on a network you trust.

## Disclaimer

Not affiliated with Rockstar Games. Intended for single-player use; don't use it in ways that violate the game's terms.
