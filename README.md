![LED strip controller](docs/leds.png)

# LED Strip Controller

A small Python library of animation effects and color utilities for NeoPixel / WS2812 LED strips, built on top of Adafruit CircuitPython NeoPixel. It includes a local browser-based simulator so you can preview effects on a virtual strip before running them on Raspberry Pi hardware.

## Features

- 40+ ready-made effects: wipes, chase, comets, scanners, pulses, sparkles, gradients, fireworks, and more.
- Color helpers: blending, scaling, HSV conversion, gamma correction, rainbow wheel, hex conversion.
- Theme presets that remap effect colors (Christmas, Halloween, The Blues, etc.).
- Web simulator with tabs for single effects, saved sequences, controllers, and controller groups, with optional physical LED output.
- Named strip groups own a sequence and hours of operation; running a group runs its sequence synchronized across its strips.
- Sequences are persisted in a local SQLite database.
- Raspberry Pi strip profiles (GPIO pin, pixel order, chipset, DMA, etc.) are stored locally. Brightness belongs to individual effects.

## Setup

Create a local virtualenv in `venv/` and install dependencies:

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

Activate it or call it directly:

```bash
source venv/bin/activate
# or
./venv/bin/python your_script.py
```

## Web interface

Run the simulator from the project root:

```bash
./venv/bin/python scripts/controller.py
```

Then open <http://localhost:8765>. Set `PORT=<port>` to use a different port. The server binds `0.0.0.0` by default and prints the auto-detected LAN URL; set `HOST=<ip>` to override the bind address.

The LED strip preview stays visible at the top on every tab. Use `?tab=effectsTab|sequenceTab|configTab|groupsTab` to select a tab directly. Saved data lives in `./db/lights.db`; override with `PIXELFX_DB=/path/to/lights.db`.

### Effects tab

Click any discovered effect to run it on the virtual strip using the currently selected theme. The **Effect parameters** panel exposes editable settings (speed/duration, colors, intensity, direction, density, etc.) for the selected effect; colors accept hex (`#ff0000`) or `r,g,b`. The Stop button interrupts the running effect.

![Effects tab](docs/effects_tab.png)

### Sequences tab

Build a list of steps, where each step is either an effect (with a theme, cycle count, and optional JSON parameter overrides such as `{"duration_ms":500}`) or a previously saved sequence. Steps can be reordered by dragging the `☰` handle, copied, or removed. Set playlist loops to `0` to repeat forever, or a positive number to run the sequence a fixed number of times.

Sequences are reusable definitions. They do not target strips/controllers directly; assign a sequence to a group on the Groups tab, then run the group.

Nested sequences run with their own themes and repeat counts. Adding a saved sequence that loops forever shows a warning, since later steps may never run. Direct and indirect self-inclusion is blocked when saving to prevent recursion loops.

Sequences can be saved, edited, duplicated, reordered (drag the `☰` handle in the saved list), exported/imported as JSON, and deleted. The **Undo** button reverts the last builder edit. Steps are validated before save (unknown effects/themes, invalid cycles, missing or circular saved-sequence references). They are stored in `./db/lights.db` (override with `PIXELFX_DB=/path/to/lights.db`).

![Sequences tab](docs/sequences_tab.png)

### Controllers tab

Store one or more Raspberry Pi strip/controller profiles. Available settings include:

- GPIO pin (e.g. `D18`, `D21`)
- Pixel count
- Pixel order (`GRB`, `RGB`, `BGR`, `RGBW`, etc.)
- Chipset (`WS2812B`, `WS2811`, `SK6812`, NeoPixel)
- PWM frequency and DMA channel
- Signal inversion
- Active-strip flag
- Live controller status (idle, running with source, or outside hours)

The active strip's pixel count is applied to the simulator. To drive real LEDs, check **Enable physical hardware output**, choose a backend (`auto` tries Adafruit NeoPixel via `board`/`neopixel`, then `rpi_ws281x`), save the controller, and make it active. Effects and group sequences then mirror to the physical strip(s) as well as the browser preview. The **Test hardware** button flashes red/green/blue then clears the strip. Hardware support requires a Raspberry Pi with the matching drivers installed (and usually root access); on other machines the simulator continues with the virtual strip only.

![Controllers tab](docs/configuration_tab.png)

### Groups tab

Create named, reusable groups of configured strips. Each group has one associated sequence and optional hours of operation. A strip can belong to only one group.

To synchronize two strips, create a group here, select both strips, choose a saved sequence, and save. Use **Run** to start the group's sequence; the same frames are mirrored to every strip in the group in sync. When group hours are enabled, runs are blocked outside the configured on/off window (overnight windows such as `22:00`–`06:00` are supported). On transition into the window, the group reports it is open. When the window closes, the current run is stopped and the group's physical LEDs are cleared. Strips not in a group have no hours restriction.

![Groups tab](docs/groups_tab.png)

## Themes

Select a theme in the top bar to change the default colors used by effects. Available themes:

- Classic
- Christmas
- Halloween
- Ocean
- Fire
- Pastel
- Patriotic
- The Blues

Sequences can override the global theme per step.

## Using the library

### Wrap an existing NeoPixel strip

```python
import board
import neopixel
from pixelfx import NeoPixelFX, colors

strip = neopixel.NeoPixel(board.D18, 30, brightness=0.3, auto_write=False)
fx = NeoPixelFX(strip)

fx.fill(colors.RED)
fx.color_wipe(colors.GREEN, duration_ms=1000)
fx.rainbow_cycle(wait=0.01, iterations=2)
fx.comet(colors.CYAN, tail=6)
fx.scanner(colors.MAGENTA)
fx.pulse(colors.GOLD, cycles=2)
fx.twinkle(iterations=100)
fx.clear()
```

### Functional helpers

```python
from pixelfx import effects, colors

effects.color_wipe(strip, colors.BLUE, duration_ms=1000)
effects.rainbow_cycle(strip)
```

### Color utilities

```python
from pixelfx import colors

colors.RED
colors.wheel(128)                  # rainbow wheel color (0-255)
colors.blend(colors.RED, colors.BLUE, 0.5)
colors.scale_color(colors.GREEN, 0.2)
colors.hex_to_rgb(0xFF8800)
colors.rgb_to_hex((255, 136, 0))
colors.hsv_to_rgb(120, 1.0, 1.0)
colors.gamma_correct((100, 50, 200))
```

## Raspberry Pi hardware

Edit and run the hardware demo (WS2812 access usually requires root):

```bash
sudo ./venv/bin/python scripts/demo_hardware.py
```

The values in that script (`PIN`, `NUM_PIXELS`, `ORDER`) correspond to the settings available in the web Controllers tab. Brightness is controlled by individual effects rather than the strip profile.

## Included effects / functions

- `clear`, `fill`, `set_pixel`, `set_range`, `set_all`
- `color_wipe`, `color_wipe_clear`
- `blink`, `strobe`, `pulse` / `breathe`
- `theater_chase`, `theater_chase_rainbow`
- `candy_cane`, `bounce`, `cylon_multi`
- `chase`, `chase_range`, `comet`, `comets_explode`, `comets_explode_flashy`, `scanner`
- `rainbow`, `rainbow_cycle`, `rainbow_chase`, `breathing_rainbow`
- `sparkle`, `twinkle`
- `alternating`, `gradient`, `color_cycle`, `running_lights`, `ripple`, `color_morph`, `sunset`, `lava_lamp`, `dual_gradient_sweep`
- `fade_in`, `fade_out`, `crossfade`
- `color_drops`, `color_drops_every_n`, `splat`
- `firework`, `firecrackers`, `surge`, `flick`, `slow_color_change`
- `halves`, `split_sweep`

## Examples

- `scripts/demo_hardware.py` – real hardware demo (edit pin/count for your setup)
- `scripts/demo_mock.py` – runs locally with a fake in-memory strip (no LEDs)
- `scripts/controller.py` – browser simulator with effects, sequences, controllers, and groups tabs

The simulator's implementation lives in `scripts/pixelfx_web/` (`config.py`, `themes.py`,
`db.py`, `hardware.py`, `strips.py`, `simulator.py`, `http_handler.py`, and `ui/` assets);
`scripts/controller.py` is the entry point and re-exports its public API.

Run the mock demo:

```bash
./venv/bin/python scripts/demo_mock.py
```

## Notes

- On Raspberry Pi, driving WS2812 LEDs usually requires running as root.
- `auto_write=False` is recommended for animations; effects call `show()` per frame.
- The web simulator runs effects on an in-memory strip and streams frames to the browser; it does not drive physical LEDs directly. Use `scripts/demo_hardware.py` for physical output. Effect parameters are also available from Python (see `WebStrip` / `run_effect`).
- SQLite data lives in `./db/lights.db` by default and is created automatically.
