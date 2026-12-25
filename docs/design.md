# Design notes

Why Nova looks and works the way it does, including what changed along the way.

## The shell

### Tilting the screen

The first version held the screen upright. On a desk or nightstand that makes you tilt your head up, because people naturally look slightly down at things below eye level.

A relaxed gaze falls roughly 10 to 15° below horizontal, so I tilted the screen back 12.5°.

![CAD views of the shell before and after tilting the screen](images/design-screen-angle.jpg)

### Giving the speakers room

The first speaker mounts were shallow, with very little air behind each speaker. The whole shell buzzed when sound played.

I made the mounts deeper, which gives each speaker more air and passes less of its vibration into the shell. A sphere makes this harder than a box would.

![CAD views of the speaker mount before and after deepening it](images/design-speaker-cavity.jpg)

### The base

The first base only kept the sphere from rolling. I reshaped it so the two look like one product.

![CAD views of the base before and after the redesign](images/design-base.jpg)

### Remodeling it

I lost the original SolidWorks files and rebuilt the shell. The new version keeps the sphere and the 12.5° tilt, with these changes:

- **A flat front instead of a deep round pocket.** It's easier to model.
- **Speakers on the sides**, behind their own grilles.
- **The screen as the lid.** It screws onto crossbars in the opening, so the shell can print in one piece and still open.

![The current shell in CAD, see-through and cut away](images/shell-current.jpg)

## The interface

<p align="center">
  <img src="images/ui-mockup.jpg" width="300" alt="The original home screen mockup: a pixel clock and four black circles on a circuit-board drawing">
  <img src="images/first-prototype.jpg" width="400" alt="An early version of the home screen running on the round display">
</p>

*The mockup, made in Canva, and an early version running on the screen.*

- **A light card sits behind the clock.** The circuit-board background is busy, and text was hard to read on it.
- **Everything is placed from the center of the circle**, so nothing lands in corners the screen doesn't have.
- **Lists have pages.** Scrolling didn't work well on this touchscreen.

## The software

| Choice | Why |
| --- | --- |
| One realtime voice model | It hears and speaks directly. Chaining speech-to-text, a chat model and text-to-speech adds delay and more places to fail |
| Wake word on the Pi | A device that's always listening shouldn't stream the room to the internet |
| Wake word needed for most requests | Nova used to keep listening after every answer, and it heard itself and kept talking. Now it listens again only after asking you something |
| "Hey Jarvis" by default | I trained "Habibi" and tried it, then went back to the built-in word |
| Lists stored on the Pi | To-dos and alarms need no account. I looked at syncing with OneNote, but it needs an app registration my personal account couldn't create |
| Wall power | Batteries needed extra parts and charging, for something that stays in one place |
| Speakers on the screen board | It already has an amplifier, so there's no separate board or GPIO wiring |

## Status

Nova is finished: the shell is printed and everything is assembled inside it.

<p align="center">
  <img src="images/nova-finished.jpg" width="480" alt="The finished Nova on a desk: a white sphere on a black round base, with the round screen showing the time, the weather and four app circles">
</p>

*The finished build. The final CAD files aren't in this repo yet.*

The full write-up, with hand calculations and figures, is in the [Pi-Talk design document](https://docs.google.com/document/d/1aebxPtyBnlzbNiULjDT9bF9DWX68LHMqPvhm_yfcHi4/edit?usp=sharing).
