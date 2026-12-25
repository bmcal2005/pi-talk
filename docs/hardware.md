# Hardware and wiring

Build and test everything on a desk first, then move it into the shell.

## Parts

| Part | What I used | Connects to |
| --- | --- | --- |
| Computer | Raspberry Pi 4B with a microSD card | Everything below |
| Screen | [Waveshare 5" round HDMI touchscreen](https://www.waveshare.com/5inch-1080x1080-lcd.htm), 1080 × 1080 | Pi micro-HDMI and Pi USB |
| Speakers | Two round 8 Ω, 2 W speakers, about 55 mm across | The screen's 4-pin speaker port |
| Speaker plug | 4-pin plug with wires, 1.25 mm pitch | Soldered to the speakers |
| Microphone | Wireless mic with a USB receiver | Any Pi USB port |
| Power | USB-C charger, 5 V and 3 A | Pi USB-C port |
| Cables | HDMI to micro-HDMI, and USB-A to USB-C | Screen to Pi |
| Shell | 3D printed | |

8 Ω, 2 W is what Waveshare recommends for this screen.

## Wiring

```mermaid
flowchart LR
    wall["USB-C charger<br>5 V, 3 A"] -->|USB-C| pi["Raspberry Pi 4B"]
    pi -->|"micro-HDMI: picture and sound"| screen["Round touchscreen"]
    pi <-->|"USB: power and touch"| screen
    mic["Wireless mic receiver"] -->|USB| pi
    screen -->|"4-pin plug, wires 1 and 2"| s1["Speaker 1"]
    screen -->|"4-pin plug, wires 3 and 4"| s2["Speaker 2"]
```

1. Connect the Pi's micro-HDMI port next to its USB-C power port to the screen's HDMI port.
2. Connect a Pi USB port to the screen's USB-C touch port. This cable also powers the screen.
3. Plug the mic receiver into another Pi USB port.
4. Plug the speakers into the screen's 4-pin speaker port.
5. Connect the charger last.

Nothing uses the Pi's GPIO pins. Sound travels over HDMI, and the amplifier on the screen board drives the speakers.

### Speaker plug

The pins on the screen's speaker port are **+ − − +**, so each speaker gets two neighboring pins. These are the wire colors on my plug:

| Pin | Plug wire | Speaker wire |
| --- | --- | --- |
| 1 (+) | White | Speaker 1 red |
| 2 (−) | Yellow | Speaker 1 black |
| 3 (−) | Red | Speaker 2 **black** |
| 4 (+) | Black | Speaker 2 **red** |

Pins 3 and 4 look backwards because the plug's colors only mark the order of its wires. They don't mean + and −. Yours may differ, so go by pin position.

Unplug the screen before you solder. Cover each joint separately with heat shrink or electrical tape so + and − can't touch. A reversed speaker isn't damaged, but the two will partly cancel each other and lose bass.

<p align="center">
  <img src="images/bench-wiring.jpg" width="460" alt="The Pi sitting on the back of the round screen, with USB cables and two round speakers connected by thin colored wires">
</p>

*An early bench test. The speaker wires pass behind the Pi to the screen board.*

### Why not batteries?

The original plan was two 18650 cells and a buck converter, which I estimate would last 2 to 3.5 hours per charge. Nova now runs from the wall, like an Alexa. If you try batteries anyway, never connect them straight to the Pi: two cells in series give 7.4 to 8.4 V, and the Pi takes 5 V.

## Test each part

Run these on the Pi before closing anything up.

| Check | How | You should get |
| --- | --- | --- |
| Screen and touch | Tap around the desktop | The picture fills the circle and taps land where you touch |
| Speakers | `speaker-test -c2 -t wav` | "Front left" and "front right" from different speakers |
| Mic is found | `arecord -l` | Your mic, with a card number |
| Mic records | `arecord -D plughw:3,0 -f S16_LE -r 16000 -d 5 test.wav && aplay test.wav` | Your own voice. Use your card number in place of `3` |
| Power | `vcgencmd get_throttled` | `throttled=0x0`. Anything else means the Pi has been short of power or too hot |
| Heat | `vcgencmd measure_temp` | Stays well under 80 °C, where the Pi starts slowing down |

If the picture is wrong, follow the Raspberry Pi section of the [Waveshare wiki](https://www.waveshare.com/wiki/5inch_1080x1080_LCD). If there's no sound, set the Pi's audio output to HDMI by right-clicking the speaker icon in the top bar.

## The shell

<p align="center">
  <img src="images/shell-current.jpg" width="640" alt="Two CAD views of the shell: a see-through view showing the tilted screen and speaker grilles, and a cutaway showing the inside">
</p>

*The SolidWorks model of the shell.*

<p align="center">
  <img src="images/nova-finished.jpg" width="420" alt="The finished Nova on a desk: a white sphere on a black round base, with the round screen showing the time, the weather and four app circles">
</p>

*The printed shell with everything inside.*

It's a 200 mm sphere on a round base. The front is cut flat and tilted 12.5° so the screen faces up toward you. The speakers sit behind slotted grilles on both sides. The [design notes](design.md) explain why.

| Dimension | Value | Source |
| --- | --- | --- |
| Sphere | Ø 200 mm | Design |
| Screen tilt | 12.5° | Design |
| Screen glass | Ø 150 mm, 7 mm thick | Waveshare drawing |
| Visible display | Ø 127.6 mm | Waveshare drawing |
| Screen depth with its circuit board | 18 mm | Waveshare drawing |
| Screen mounting holes | Four M4 in a 75 × 75 mm square, centered | Waveshare drawing |
| Speaker diameter | About 55 mm | Measured |
| Speaker depth | About 32 mm | Estimated from a photo, so measure yours |

The [`hardware/`](../hardware) folder has stand-in models of the screen and speaker for checking the fit in CAD. They aren't printable parts. The shell files aren't in the repo yet.

### Printing

The shell prints in one piece with the flat screen face down. The walls lean out from there without much overhang, and tree supports hold up the back of the dome. The print is about 200 mm wide, so check your printer's bed.

### Assembly

1. Run every test above one more time.
2. Fix the speakers in place behind the side grilles.
3. Mount the Pi on the back of the screen with M2.5 standoffs. Leave a gap so air can move and nothing touches.
4. Bring the power cable in through the shell and plug everything in.
5. Place the mic away from the speakers, where the shell doesn't block it.
6. Put the screen in the opening and fasten it to the shell's crossbars with four M4 screws.
7. Repeat the sound, mic and temperature tests with the shell closed.

The screen works as the lid. Take out its four screws to reach the Pi again.
