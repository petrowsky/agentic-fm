# Animation Enumerations

These animation values apply to the three steps that perform layout transitions: **Go to List of Records**, **Go to Layout** and **Go to Related Record**.
FileMaker Pro 26.1.1 drops a pasted `Animation` from Go to Record/Request/Page, Go to Portal Row and Enter Browse, Find and Preview Mode.

Attribute: `Animation/@value`

FileMaker Go only. Not supported on Pro, WebDirect, Server, Cloud, Data API, or CWP.

FileMaker Pro 26.0.3 and 26.1.1 keep each value below on paste and draw its HR label (`Animation: Slide in from Left`).
With no animation it writes no `Animation` element; a pasted `None` or empty value is dropped.
Go to List of Records and Go to Layout then draw `Animation: None`; Go to Related Record draws nothing.
With New window on, Go to List of Records and Go to Related Record keep the animation and draw none.
Save a Copy as XML names the value by its HR label: `<Animation name="Slide in from Left" value="1"/>`, and `name="None" value="0"` for none.
Go to Related Record writes it inside its `Related` parameter.

## Animation Values

| HR Label | XML Value |
|---|---|
| None | *(no Animation element)* |
| Slide in from Left | `SlideFromLeft` |
| Slide in from Right | `SlideFromRight` |
| Slide in from Bottom | `SlideFromBottom` |
| Slide out to Left | `SlideToLeft` |
| Slide out to Right | `SlideToRight` |
| Slide out to Bottom | `SlideToBottom` |
| Flip from Left | `FlipFromLeft` |
| Flip from Right | `FlipFromRight` |
| Zoom In | `ZoomIn` |
| Zoom Out | `ZoomOut` |
| Cross Dissolve | `CrossDissolve` |

## LayoutDestination Values

These values are shared across steps that navigate to a layout.

Attribute: `LayoutDestination/@value`

| HR Label | XML Value | Layout Element |
|---|---|---|
| `<Current Layout>` | `CurrentLayout` | *(none)* |
| `"Layout Name" (TableOccurrence)` | `SelectedLayout` | `<Layout id="" name=""/>` |
| `"layout_name"` (by calc) | `LayoutNameByCalc` | `<Layout><Calculation>` |
| `1` (by number) | `LayoutNumberByCalc` | `<Layout><Calculation>` |
