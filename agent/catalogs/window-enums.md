# Window Enumerations

These values apply to steps that support opening in a new window, including **Go to List of Records**, **Go to Related Record**, **New Window**, and others.

## NewWndStyles Attributes

Used when `ShowInNewWindow state="True"`; FileMaker keeps the element either way.
FileMaker reads only `Styles`: the style and the Yes/No attributes are labels, and a step whose attributes disagree with `Styles` makes the integer's window.
A step inserted without its options dialog writes `Style="Document" Close="Yes" Minimize="Yes" Maximize="Yes" Resize="Yes" Styles="3606018"`, which the dialog reads as a Document with every control on (FileMaker Pro 26.0.3).

| Attribute | Values | Notes |
|---|---|---|
| `Style` | *(see Window Style Types below)* | Window style type |
| `Close` | `"Yes"`, `"No"` | Allow close button |
| `Minimize` | `"Yes"`, `"No"` | Allow minimize button |
| `Maximize` | `"Yes"`, `"No"` | Allow maximize button |
| `Resize` | `"Yes"`, `"No"` | Allow window resize |
| `DimParentWindow` | `"Yes"`, `"No"` | Dim parent window (only with ShowInNewWindow) |
| `Toolbars` | `"Yes"`, `"No"` | Show toolbars (only with ShowInNewWindow) |
| `MenuBar` | `"Yes"`, `"No"` | Show menu bar (only with ShowInNewWindow) |
| `Styles` | numeric bitmask | What FileMaker reads; the catalog's `bitmaskGroup` bit tables compute it |

## Window Style Types

Attribute: `NewWndStyles/@Style`

| HR Label | XML Value | Supported Attributes |
|---|---|---|
| Document | `Document` | Close, Minimize, Maximize, Resize, Toolbars, MenuBar |
| Floating Document | `Floating` | Close, Minimize, Maximize, Resize, Toolbars, MenuBar |
| Dialog | `Dialog` | Close, Maximize, Resize, Toolbars, MenuBar *(no Minimize, no DimParentWindow)* |
| Card | `Card` | Close, DimParentWindow only *(no Minimize, Maximize, Resize, Toolbars, MenuBar)* |

Note: Document and Floating Document do not support DimParentWindow. Only Card supports DimParentWindow.

## New Window Params

The window's name, size and position are sibling calc elements. FileMaker keeps them whether or not `ShowInNewWindow` is True, writes none that is empty, and never draws them in the step's line:

| Element | Notes |
|---|---|
| `Name/Calculation` | Window name |
| `Height/Calculation` | Window height |
| `Width/Calculation` | Window width |
| `DistanceFromTop/Calculation` | Top position |
| `DistanceFromLeft/Calculation` | Left position |
