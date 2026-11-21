# Animation Enumerations

These animation values apply to steps that perform layout transitions, including **Go to List of Records**, **Go to Layout**, **Go to Related Record**, and others.

Attribute: `Animation/@value`

FileMaker Go only. Not supported on Pro, WebDirect, Server, Cloud, Data API, or CWP.

FileMaker Pro 26.0.3 keeps each value below on paste and draws its HR label (`Animation: Slide in from Left`).
With no animation it writes no `Animation` element and draws `Animation: None`; a pasted `None` or empty value is dropped.
Save a Copy as XML names the value by its HR label: `<Animation name="Slide in from Left" value="1"/>`, and `name="None" value="0"` for none.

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
