# Step Catalog Schema Contract

This document is the **normative contract** for the structure of `step-catalog-en.json` (and any language variant such as `step-catalog-<lang>.json`).
The catalog is a machine-readable index of every FileMaker script step and the parameters each step accepts.
Multiple independent tools consume this file to convert between human-readable (HR) script text and `fmxmlsnippet` XML, to validate scripts, and to drive editor tooling.
This contract exists so those consumers agree on exactly what each field means.

## Scope and neutrality rule

This document describes **only** the catalog file and the FileMaker `fmxmlsnippet` XML it models.

> It must not reference any consumer's implementation — no source files, modules, functions, endpoints, runtime behavior, or product names of any tool that reads the catalog.

The rule is **symmetric**: it names neither converter, linter, editor, nor any other reader on any side.
Each consumer documents how it uses the catalog in its own repository.
Keeping this file implementation-neutral is what makes it a shared contract rather than one tool's documentation.
The catalog is published from a single source-of-truth repository; downstream consumers sync the file from there and should pin to a specific revision so a schema change is a deliberate, reviewable update.

## Top-level structure

The file is a JSON array of **step entries**.
Each entry is an object with the following top-level keys.

| Key             | Type           | Required | Meaning                                                                                                                                                                                                 |
| --------------- | -------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`          | string         | yes      | The step's display name, exactly as FileMaker shows it (e.g. `"Set Variable"`, `"# (comment)"`). The primary lookup key.                                                                                |
| `id`            | integer        | yes      | FileMaker's internal step id, emitted as `<Step id="N">`. May be `0` for steps whose id FileMaker reassigns on paste.                                                                                   |
| `category`      | string         | yes      | The step's palette category (e.g. `"control"`, `"navigation"`). Grouping/discovery aid only.                                                                                                            |
| `selfClosing`   | boolean        | yes      | `true` → the step emits as `<Step ... />` with no children; `false` → `<Step ...>...children...</Step>`.                                                                                                |
| `params`        | array          | yes      | Ordered list of parameter objects. See **Parameter objects**. May be empty.                                                                                                                             |
| `hrSignature`   | string \| null | yes      | A human-readable template showing the HR rendering of the step's parameters. A display/authoring hint, **not** a parse grammar. The Monaco editor derives its tab-completion snippet (ordered tab-stops + block scaffold) from this — see `webviewer/src/editor/language/completion.ts` `deriveSnippet`. |
| `blockPair`     | object \| null | yes      | Non-null only for steps that open/close a block (If/End If, Loop/End Loop, etc.). See **Block pairs**.                                                                                                  |
| `status`        | string         | yes      | Maintenance state of the entry: `"complete"`, `"auto"`, or `"unfinished"`. Consumers should treat only `"complete"` entries as fully reliable.                                                          |
| `helpUrl`       | string         | yes      | Link to the step's official documentation. Reference only.                                                                                                                                              |
| `snippetFile`   | string         | no       | Path, relative to the catalog-maintenance corpus, of the reference XML example the entry was derived from. **Maintenance provenance only** — not part of the runtime contract; consumers may ignore it. |
| `notes`         | string         | no       | Free-text behavioral notes scoped to the whole step (as opposed to a single param).                                                                                                                     |
| `fmMin`         | string         | no       | The first FileMaker version that has the step, `"any"` or `"unknown"`. See **Version data**. Absent means unknown.                                                                                      |
| `fmMinSource`   | string         | with `fmMin` | How `fmMin` is known: `"measured"` or `"documented"`. See **Version data**.                                                                                                                         |

### Block pairs

```json
"blockPair": { "role": "close", "partners": ["Open Transaction"] }
```

- `role` — one of `"open"`, `"middle"`, `"close"`.
- `partners` — array of step names that complete the block.

## Parameter objects

`params` is an **ordered** array.
The order is normative.

> **Param ordering is XML serialization order.**
> Parameters MUST appear in the order FileMaker serializes the corresponding child elements/attributes within the step's XML.
> Consumers emit and read parameters positionally against this order, so it is what guarantees HR↔XML round-trip fidelity.
> `hrSignature` separately conveys how parameters are arranged for a human reader; the two orders may differ, and `hrSignature` is never used to determine emission order.

Every parameter object has these base keys:

| Key          | Type           | Required | Meaning                                                                                                                                                                       |
| ------------ | -------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `xmlElement` | string         | yes      | The XML element (or `Element/@attr` path) this parameter maps to. See **Element-path forms**.                                                                                 |
| `type`       | string         | yes      | The parameter's structural classification. See **Parameter types**.                                                                                                           |
| `hrLabel`    | string \| null | yes      | The label shown in HR (e.g. `"Target"`). `null` means the value is positional/inline with no label.                                                                           |
| `required`   | boolean        | usually  | Whether FileMaker always serializes this element, even when empty/default. A required param round-trips even at its default value; an optional one may be omitted when unset. |

### Element-path forms

- `"xmlElement": "Calculation"` — a child element named `Calculation`.
- `"xmlElement": "UniversalPathList/@type"` — the `type` **attribute** on the `UniversalPathList` element (used when one element carries both text content and an attribute that are modeled as separate params).

### Common optional keys

| Key              | Applies to               | Meaning                                                                                                                         |
| ---------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `xmlAttr`        | `boolean`, `enum`, flags | Name of the attribute carrying the value (e.g. `"state"`, `"value"`, `"type"`).                                                 |
| `defaultValue`   | most                     | The value FileMaker writes when the param is at its default. Used to decide omission and to fill required-but-empty elements.   |
| `wrapperElement` | `namedCalc`, `fieldOrVariable` | The element that wraps a `<Calculation>` child (e.g. `<Count><Calculation/></Count>`), or a `fieldOrVariable`'s `<Field>` target (Print PDF's `<UsePrintOptionsFrom><Field>$u</Field></UsePrintOptionsFrom>`; written with no `<Text/>` marker). The param then keys off it. |
| `wrapperAttr`    | `namedCalc`              | A literal attribute string FileMaker places on the wrapper (e.g. `custom="True"`), emitted verbatim.                            |
| `parentElement`  | any nested param         | The ancestor element this param nests inside (e.g. a calc that lives under `<Source>` or under a step-named container element). |
| `notes`          | any                      | Free-text behavioral notes for this param. **Canonical key is `notes`.** See **Known inconsistencies**.                         |
| `fmMin` / `fmMinSource` | any               | The first FileMaker version that has the element or attribute this param models, and how that is known. Absent: inherits the step's. See **Version data**. |

## Parameter types

Types fall into four groups.
Each is defined by the XML it produces.

### Scalar and calculation types

| `type`        | XML shape                                                        | Notes                                                                                                  |
| ------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `boolean`     | `<El xmlAttr="True\|False"/>`                                    | Two-state attribute. `invertedHr` may flip the HR sense.                                               |
| `enum`        | `<El xmlAttr="value"/>` or `<El>value</El>`                      | Choice value. See **The enum key family**.                                                             |
| `calculation` | `<Calculation><![CDATA[expr]]></Calculation>`                    | A bare calculation child of the step.                                                                  |
| `calc`        | `<Calculation><![CDATA[expr]]></Calculation>`                    | A calculation that nests inside a `parentElement` wrapper rather than sitting directly under the step. |
| `namedCalc`   | `<Wrapper><Calculation><![CDATA[expr]]></Calculation></Wrapper>` | Calculation wrapped by `wrapperElement` (optionally with `wrapperAttr`).                               |
| `text`        | `<El>literal text</El>`                                          | Literal element text content.                                                                          |

```json
{
  "xmlElement": "Count",
  "type": "namedCalc",
  "hrLabel": "Amount (bytes)",
  "wrapperElement": "Count"
}
```

### Reference types

These resolve to FileMaker objects.
Field/script/layout/table identity (ids, names, table-occurrence attributes) is provided by the consumer's resolution context; this contract only specifies the element shape.

| `type`                                          | XML shape                                                                                                                                     |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `field`                                         | `<Field table="TO" id="N" name="FieldName"/>`                                                                                                 |
| `fieldOrVariable`                               | Dual form: a field ref `<Field table="" id="0" name=""/>`, **or** a variable `<Field>$var</Field>` accompanied by a leading `<Text/>` marker. |
| `script`                                        | `<Script id="N" name="ScriptName"/>`                                                                                                          |
| `layout`                                        | `<Layout id="N" name="LayoutName"/>` — shape may be governed by a `discriminator` (see below).                                                |
| `tableOccurrence`, `tableRef`, `tableReference` | A `<Table ...>` reference. (Three spellings exist for historical reasons — see **Known inconsistencies**.)                                    |
| `fileReference`                                 | `<FileReference>...</FileReference>` — a file path/reference element.                                                                         |
| `reference`                                     | A generic name-only object reference FileMaker re-resolves by name on paste (e.g. a custom menu set). Built-in members FileMaker resolves by id instead are listed as `enumValues` (the id FileMaker writes) + `hrEnumValues` (the name it displays) and emit with their id. |

### Structured (container) types

These model a subtree.
Their internal grammar is given by a `fields` array and/or the entry keys below.
See **Nested field grammar**.

| `type`           | Shape                                                                                                                                                                                             | Key extra fields                                                                               |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `attrGroup`      | One container element carrying a set of attributes and/or child elements.                                                                                                                         | `fields[]`                                                                                     |
| `fieldList`      | An ordered list of field entries (each an entry element or a bare `<Field>`), optionally with a per-entry attribute.                                                                              | `entryElement`, `entryAttr`, `entryAttrDefault`, `fieldWrapper`, `fieldFixedAttrs`, `fields[]` |
| `repeatGroup`    | A bounded, repeated entry element each carrying attributes and/or a calc.                                                                                                                         | `entryElement`, `fields[]`                                                                     |
| `parametersList` | A `Count`-attributed container with one `<P><Calculation/></P>` child per item; `Count` must equal the child count.                                                                               | —                                                                                              |
| `tableList`      | A container holding `<Table id="" name=""/>` children.                                                                                                                                            | `parentElement`                                                                                |
| `findRequests`   | The find-request `<Query>` subtree. Its internal grammar is defined in the sibling `find-requests.md` spec.                                                                                       | —                                                                                              |
| `complex`        | **Legacy/escape hatch.** Structure not modeled in the schema; the consumer must derive it from `notes` or the reference example. Prefer migrating these to `attrGroup`/`fieldList`/`repeatGroup`. |

### Presence-flag types

| `type`        | Meaning                                                                                                                                                 |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `flagElement` | An empty marker element: **present = on, absent = off** (e.g. `<Overwrite/>`).                                                                          |
| `flagBoolean` | A `boolean` whose HR rendering is flag-style — shown only when "on", omitted otherwise — but which still serializes as an attribute (`xmlAttr`) in XML. |

`flagStyle: true` may also appear on an `enum` to mark that the HR shows the value only for the non-default case (and hides the default), while XML always carries the attribute.

`flagStyle: true` on a `boolean` is the machine-readable form of `flagBoolean`, and it is what the converter actually reads — describing the behavior only in `notes` leaves the parser looking for a `Label: value` token that the bare label never matches, so the orphaned label is handed to the next positional param instead.
For such a param the HR **presence is the value**: label present = `True`, label absent = `False`.
`defaultValue` documents FileMaker's default for a freshly added step and must never answer for an absent flag — otherwise a flag defaulting to `True` cannot be switched off from HR at all.
With `invertedHr: true` as well, the flag is drawn when the attribute is `False`: label present = `False`, label absent = `True` (Convert File's `Open File` is drawn when `Option` is `False`).

A param FileMaker renders with **no** HR token needs `hrHidden: true` for the same reason: without it the converter emits a stray bare `On`/`Off` and the param can swallow a positional token belonging to a real one.
Whether a given boolean renders bare, labeled, or not at all is a per-step FileMaker fact — confirm it against FileMaker's own rendering rather than inferring it from `params[]`.

## The enum key family

An `enum` (or `enum`-like) param may carry several value lists with distinct roles.
Define them precisely:

| Key             | Meaning                                                                                                                                                                                      |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `enumValues`    | The canonical value set. **These are the literal XML values** unless `xmlEnumValues` is also present.                                                                                        |
| `xmlEnumValues` | The literal XML values, when they differ from the human-facing `enumValues`. When present, this is authoritative for what XML carries.                                                       |
| `hrEnumValues`  | A map from XML value → HR display string (e.g. `{ "Current": "Current Window" }`).                                                                                                           |
| `enumStyle`     | How the value is carried. `"text"` means the value is the element's **text content** (`<El>value</El>`); absence (with an `xmlAttr`) means it is an **attribute** (`<El xmlAttr="value"/>`). |
| `fmMinValues`   | A map from XML value → `{ "fmMin": …, "fmMinSource": … }`: the first FileMaker version that accepts that value. Keys must be members of `enumValues`. See **Version data**.                               |

> **Authoring requirement:** `enumValues`/`xmlEnumValues` must be the exact literals FileMaker writes to XML (e.g. `LayoutNameByCalc`, not the dialog label `Layout Name by Calc`).
> Human-facing labels belong in `hrEnumValues`/`hrLabel`, never substituted for the XML literal.

```json
{
  "xmlElement": "Window",
  "type": "enum",
  "xmlAttr": "value",
  "defaultValue": "ByName",
  "enumValues": ["ByName", "Current"],
  "hrEnumValues": { "ByName": "ByName", "Current": "Current Window" }
}
```

## Nested field grammar

Structured types (`attrGroup`, `fieldList`, `repeatGroup`) describe their subtree with a `fields` array.
Each field object uses `key` + `kind`:

| `kind`            | Produces                                                   | Relevant keys             |
| ----------------- | ---------------------------------------------------------- | ------------------------- |
| `attr`            | An attribute on the container/entry element.               | `xmlAttr`, `defaultValue` |
| `calc`            | A `<Calculation>` child, optionally inside `childElement`. | `childElement`            |
| `text`            | Literal text content, optionally inside `childElement`.    | `childElement`            |
| `field`           | A `<Field>` reference.                                     | —                         |
| `fieldOrVariable` | The dual field/variable form (see reference types).        | —                         |
| `script`          | A `<Script>` reference.                                    | —                         |
| `group`           | A nested child element with its own `fields[]`.            | `element`, `fields[]`     |

Field-object keys:

| Key            | Meaning                                                                 |
| -------------- | ----------------------------------------------------------------------- |
| `key`          | Stable identifier for the field (HR token name / internal handle).      |
| `kind`         | One of the kinds above.                                                 |
| `xmlAttr`      | Attribute name when `kind: "attr"`.                                     |
| `defaultValue` | Default for the field. On a `calc` / `text` field, the value the group's default element holds (read only by `hrOmitAtDefault`). |
| `childElement` | Wrapping element for `calc`/`text` kinds (empty string = direct child). |
| `element`      | Element name when `kind: "group"`.                                      |
| `fields`       | Nested field list when `kind: "group"`.                                 |
| `requireAttr`  | Marks an attribute FileMaker always serializes.                         |
| `optional`     | Marks a field that may be absent.                                       |
| `hint`         | A short meaning of the field's value for an agent writing the step (Import Records' `FieldNameRow`: 0-based, a first row of field names is 0). For tools that list a step's keys; no converter reads it. |
| `defaultWhenGiven` | On an `attr` field: the value the attribute must hold when the HR gives a named sibling key, in the group's own `key=value, …` grammar, read in order (the first given sibling wins). HR→XML writes it when the attribute is absent or at its plain `defaultValue` (an `optional` attribute included) and reports any other value the HR writes, which it keeps. XML→HR is unchanged. Import Records' and Convert File's Profile: DataType is `"XML "` once XMLType, XMLFile, XMLHttp or XMLCalc is given, XMLType follows the XML source key and XSLType the style sheet key, since FileMaker drops an XML source whose DataType or XMLType it is left to supply. |
| `fmLineDraw`   | FileMaker's own line draws this field in the group's slot, the drawn fields joined by `; ` in field order, and nothing else of the group. `value` / `fileName` (a `text` / `calc` field): the value bare, left out when empty, `fileName` cut to the part after the last `/` (Convert File's XML source: `$xml; s.xsl`). `labeledQuoted`: `<fmLineLabel>: "<value>"`, straight quotes, the value unescaped and drawn even when empty or absent (an Excel source's `Source: ""; Worksheet: "Sheet2"`). `token` (a `calc` / `text` / `script` field): the field is drawn as tokens of the line itself, the group's drawn fields joined by ` ; `: `<fmLineLead> ; <value>` with a lead, `<fmLineLabel>: <value>` with a label, else the value (curly-quoted with `fmLineCurly`); an empty or absent value draws `fmLineEmptyAs` (behind the label, never behind the lead) or nothing without one, even with the group element absent (Perform Script on Server with Callback: `Callback script specified: By name ; $n ; Parameter: $p`). The converters here have no line form; HR → XML reads back only a group whose one drawn field is drawn `value`: a labeled body naming none of the group's keys is that field's value (`To: $to` reads as `value=$to`). |
| `fmLineLabel`  | The label a `labeledQuoted` or `token` field is drawn behind (`Source`, `Worksheet`, `Parameter`). |
| `fmLineLead`   | A `token` field: the token drawn before a value it holds (`Callback script specified: By name`). |
| `fmLineEmptyAs` | A `token` field: what is drawn for an empty or absent value (`Callback script specified: From list`, `<unknown>`, `   `). |
| `fmLineCurly`  | A `token` field: a value drawn in curly quotes (a script name, `“Sandbox”`). |
| `fmLineDrawWhen` | Draws the field only while a sibling field of the same group element holds one of the listed values, in the group's own `key=value, …` grammar, the items OR'd, an absent attribute read as its `defaultValue` and an absent `calc` / `text` / `script` as `""` (Import Records and Convert File draw `Source` and `Worksheet` only for `DataType=XLSX, DataType="XLS "`; Perform Script on Server with Callback draws its callback `Script` only for `Specified=""`). Absent: always drawn. |

`fieldList`-specific entry keys:

| Key                | Meaning                                                                                             |
| ------------------ | --------------------------------------------------------------------------------------------------- |
| `entryElement`     | The wrapper element per entry (e.g. `ExportEntry`, `Sort`). Absent → entries are bare `<Field>`.    |
| `entryAttr`        | An attribute placed on each entry (e.g. `map`, `GroupByFieldIsSelected`, `type`).                   |
| `entryAttrDefault` | Default for `entryAttr`.                                                                            |
| `fieldWrapper`     | An element wrapping the `<Field>` inside each entry (e.g. `<PrimaryField><Field/></PrimaryField>`). |
| `fieldFixedAttrs`  | Fixed attributes FileMaker always writes on each entry's `<Field>` (e.g. `FieldOptions="0"`).       |
| `hrEntrySuffix`    | On a `fieldFixedAttrs` field: the attribute is the field's own setting, not fixed. HR writes it after the entry's value as this separator and the value, only when it differs from the field's default in that step, and reads it back from the last separator in the value (Import Records' FieldOptions: `Invoices::Name=Import:0`). An entry with a suffix and no value takes `entryAttrDefault`. |
| `defaultWhenTrue`  | On a `fieldFixedAttrs` field: a boolean option of the same step, `"<attrGroup param key>/<field key>"`, that switches the field's default to `defaultWhenTrueValue` while it is `True` (its own `defaultValue` when the step states none). Applies both ways: HR→XML writes it for an entry with no suffix, XML→HR leaves out a suffix equal to it. Import Records' FieldOptions is 2 (Perform auto-enter options) while `ImportOptions/AutoEnter` is True, as FileMaker's own dialog sets it; FileMaker turns 2 into 0 on a field without auto-enter options. HR → XML reads the option from its group's HR token, so that group must print the option whenever it is not its default. |
| `defaultWhenTrueValue` | The default while the `defaultWhenTrue` option is True. |

```json
{
  "xmlElement": "TargetFields",
  "type": "fieldList",
  "hrLabel": "Import fields",
  "entryAttr": "map",
  "entryAttrDefault": "Import",
  "fieldFixedAttrs": [
    {
      "key": "FieldOptions",
      "kind": "attr",
      "xmlAttr": "FieldOptions",
      "defaultValue": "0",
      "hrEntrySuffix": ":",
      "defaultWhenTrue": "ImportOptions/AutoEnter",
      "defaultWhenTrueValue": "2"
    }
  ]
}
```

## Cross-cutting modifier keys

These keys refine emission/round-trip behavior and may appear on the param types noted.

| Key                | Applies to                                        | Meaning                                                                                                                                                                                                                                             |
| ------------------ | ------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `invertedHr`       | `boolean`                                         | The HR sense is the opposite of the XML attribute value (HR "on" ↔ XML `False`).                                                                                                                                                                    |
| `flagStyle`        | `enum`, attribute-style flags                     | HR shows the value only for the non-default case; XML always carries the attribute.                                                                                                                                                                 |
| `omitWhenEmpty`    | reference/optional params                         | The element is **not** emitted when unset (presence-driven), rather than emitted empty. On a bare `field` param, HR -> XML also tells its token from the next one by shape when the line is short of tokens (`Set Field [ 1 ]`). A labeled `field` param (Insert Embedding in Found Set's `Source Field`) with no token writes no `<Field>` either.                                                                                                                                                             |
| `emitEmptyDefault` | reference/optional params                         | The element **is** emitted even when empty/default, because FileMaker always serializes it.                                                                                                                                                         |
| `discriminator`    | a param whose shape/presence depends on a sibling | Names the sibling param (typically an `enum`) that governs this param's form. Example: a `Layout` param discriminated by `LayoutDestination` (none for current/original, an id/name ref for a selected layout, a calc child for the by-calc forms). |
| `textMarker`       | `fieldOrVariable`                                 | FileMaker prefixes the value with a leading empty `<Text/>` marker in both field-ref and variable forms.                                                                                                                                            |
| `hrLabelNote`      | any                                               | Free-text note explaining a conditional HR label (e.g. the label changes with another setting).                                                                                                                                                     |
| `hrSlot`           | any                                               | The param's position in the step's HR, for a step whose HR order differs from its XML order. When any param of a step sets it, HR renders and parses the params in `hrSlot` order (a param without one sorts by its catalog index) while XML keeps catalog order. Set it on every param of such a step. Show/Hide Toolbars draws `Lock` before `Include Edit Record Toolbar`; Convert File draws `Open File ; Skip Indexes ; With dialog` and the path before `Verify SSL Certificates` (FileMaker 26.0.3). |
| `hrPositionalKey`  | `repeatGroup`                                     | Names the entry `fields` key FileMaker prints bare and positionally, one token per non-empty entry, after the step's own bare params (Show Custom Dialog's input targets: `[ "T" ; "M" ; $a ; Invoices::Number ]`). Render uses that form when it loses nothing and the labeled body form otherwise; parse claims the leftover bare target tokens (a `$variable` or a `Table::Field`). |
| `hrDefault`        | `repeatGroup`                                     | The HR body of FileMaker's default content (Show Custom Dialog's OK / Cancel buttons). Render omits the token when the body equals it; emit writes it when the HR carries no token. |
| `repeatCount`      | `repeatGroup`                                     | FileMaker always serializes this many entries, padding with empty ones; emit pads to match. |
| `groupFields`      | `enum` sharing an `attrGroup`'s `xmlElement`      | The param owns no element: it is a display projection of these top-level fields (`attr` / `text`) of the sibling `attrGroup` with the same `xmlElement`, shown as a token of its own with the param's `hrLabel` / `hrEnumValues` / `hrSlot` / `visibleWhen`. Several fields join with `\|` in field order (`BlankRecord\|WithBoxes`, displayed `Blank record, with boxes`). The group's own token leaves out the fields a visible projection shows; a projection's value sets those fields of the group. A `flagStyle` projection prints its bare `hrLabel` for the non-default value and reads that label back as it (Replace Field Contents' `Skip auto-enter options` is `SerialNumbers#PerformAutoEnter` False, gated on Restore). Its param key is `<xmlElement>#<first field>` (`PDFOptions#PDFSaveType`). |
| `fmLineHidden`     | any                                               | FileMaker stores the content but never draws it in its Script Workspace line (Export Records' `Profile`, Save Records as Excel's `Worksheet`). An HR form that mirrors FileMaker's line leaves it out; a lossless HR form still prints it, labeled. |
| `hrOmitAtDefault`  | `attrGroup`, `namedCalc`, `bitmaskGroup`          | FileMaker draws nothing for the group (Speak's `SpeechOptions`, Create PDF's `Document` / `Security` / `View`, Import Records' `ImportOptions`). XML → HR prints no token while the element equals its catalog default: every non-optional attr at its `defaultValue`, every optional attr absent, a `calc` / `text` field holding its `defaultValue` when it has one and absent otherwise, every sub-group present and at default. HR → XML with no token writes that default element. Off its default the group prints its whole body. On a `namedCalc`: XML → HR prints no token while the calculation equals the param's `defaultValue`, and HR → XML with no token writes `defaultValue` (Trigger Claris Connect Flow's cURL options, which FileMaker writes on insert, never draws and sends the request with; without them it sends a bare GET). On a `bitmaskGroup`: XML → HR prints no style or controls token while the element is the first style at its `defaultFlags` (read from the integer), and HR → XML with no token writes that default (Go to Related Record and Go to List of Records, whose line never draws the window style). |
| `opaqueChildren`   | `attrGroup`                                       | Child elements of the group that FileMaker writes as stored configuration no HR can carry (Print's and Print Setup's `PlatformData`, the machine's print ticket as hex). XML -> HR leaves them out and HR -> XML writes none, so only an edit that starts from the step's original XML keeps them. A reader that reports unmodelled group content names these apart from it, and only when they hold text or child elements: FileMaker drops an empty one. |
| `mirrorOf`         | `calculation` or `text` (with `hrHidden`)         | FileMaker writes this param as a copy of a `calc` field inside a sibling `attrGroup`, named `"<group param key>/<field key>[/<field key>…]"` (Create PDF's step-level `Calculation` is `Document/Title`; Save Records as PDF's is `PDFOptions/Document/Title`; Convert File's is `Profile/XMLCalc`). For the PDF steps FileMaker adds the copy when only the field is set, fills the field from the copy when only the copy is set, and keeps the field in both when they differ; Convert File keeps the copy instead (only the field set: dropped; the two different: the copy's value in both). HR → XML writes the param from the field's value, nothing when the field is empty. XML → HR prints no token for it, and reads the field from it when the field is absent. A single segment names a sibling step-level `text` / `name` param instead (Trigger Claris Connect Flow's `Text` is `"Flow"`: FileMaker writes `<Text>` as a copy of `<Flow>` and adds it when only the flow is pasted); the param is then a hidden `text` param, written from that param's value and read back as it when the step holds no element for it. |
| `hrEmptySlotWith`  | positional params                                 | Names the param key of a sibling whose presence FileMaker draws as this param's empty slot when this param is empty, wherever the slot sits (Export Records with no path but a `<Profile>`: `Create folders: On ; ; Unicode (UTF-8)`). An empty token read at that slot means the sibling is present (an `attrGroup` with its defaults). |
| `hrNoTableBlank`   | `field`, `fieldOrVariable`                        | FileMaker draws a stored reference with no table and no field (`<Field table="" id="0" name=""/>`) as nothing in this slot. Every other single-field param draws it `<Table Missing>`, and HR prints the same; the sentinel reads back to the empty reference. Set on Fine-Tune Model's Completion Field, Perform Semantic Find's Save result and Generate Response from Model's Messages / Tool Calls (FileMaker 26.0.3). An absent `<Field>` draws no field token on any param. |
| `fmLineHiddenWhen` | any                                               | Like `fmLineHidden`, but only while every condition in the list holds, or, when a condition carries `"or": true`, every condition of one of the runs it starts (Import Records draws no path for a folder or XML source, or for an Excel `Profile`); each condition is `{ "param": <param key>, "values": [...] }` (that sibling holds one of these raw values, its default when unset) or `{ "param": <param key>, "empty": true }` (that sibling has no value: no element, or an empty one; an `attrGroup` sibling has none only when its element is absent). Either form may add `"field"`: a `/`-separated path of `fields` keys of that sibling `attrGroup` (through sub-groups), whose raw value is read instead, the field's `defaultValue` when absent (Insert File draws none of its dialog options while `DialogOptions` `enable` is `False`). With no path, Save Records as PDF and four sibling steps draw no `Automatically open` / `Create email` although they keep them on; with Restore off too, Save Records as PDF draws no records source. Save Records as Excel draws neither the flags nor, with Restore off, its records source while it has no path and no `Profile`. A `reference` sibling's raw value is its `id` (Install Menu Set draws no `Use as file default` with [File Default], `<CustomMenuSet id="0"/>`). A `flagElement` sibling's value is `True` when its element is present and `False` otherwise (Set AI Call Logging draws no `Truncate Messages` while Verbose is off). Only an HR form that mirrors FileMaker's line applies it. |
| `rosterKind`       | `reference`                                       | The kind of named object the reference names in the target file: `CustomMenuSet`, `Table` (base tables, not table occurrences) or `PrivilegeSet`. Set where FileMaker silently swaps a name the file does not have on paste (a custom menu set name it lacks becomes [File Default]; a table name it lacks draws `<Table Missing>` and copies back as `<Current Table>`; a privilege set name it lacks draws `<unknown>`), so a consumer that knows the file's objects of that kind can check the name and report one the file lacks before it is pasted. Built-ins listed in `hrEnumValues` are not checked. |
| `refuseUnknownName` | `reference` with `rosterKind`                     | `true` where the name FileMaker substitutes for one the file lacks makes the step act on something else when it runs. Truncate Table: a table occurrence name or a missing base table copies back as `<Current Table>`, and running the step deletes every record of the current layout's table with no error (FileMaker Pro 26.1.1). A consumer that knows the file's objects of that kind must not emit such a name: fail the conversion and say which names the file has. Absent = `false` (report the name, as `rosterKind` describes). |
| `fmLineToken`      | an `hrHidden` `boolean` that a sibling's `visibleWhen` gates | The bare token FileMaker draws for the param when it is on (Sort Records' `Restore`: `Sort Records [ Restore ; With dialog: Off ]`). Its state is derived from whether a gated sibling has a value, so HR→XML reads the token as a no-op when that derived state is on (a `Sort:` is given) and leaves it unplaced otherwise; it is never taken as a positional value. The lossless XML→HR form does not print it; an HR form that mirrors FileMaker's line prints it, at the param's `hrSlot`, whenever the stored state is on (FileMaker draws `Restore` for every `<Restore state="True"/>`, with or without a sort order). |
| `hrOffKeepsGated` | an `hrHidden` `boolean` that a sibling's `visibleWhen` gates | FileMaker keeps the gated params while the gate is off and draws none of them (Import Records' `Restore`, the "Specify import order" option; Export Records' `Restore`, "Specify export order"). XML→HR: with the gate off, a gated param is printed when it differs from its default (an enum: not its default's label), and the gate prints `<hrLabel>: Off` when any is printed; with the gate on and no gated param printed, it prints `<hrLabel>: On` (Sort Records' `Restore`, "Specify sort order", stored on with no sort order); a display projection's field stays out of its group's body. HR→XML: `<hrLabel>: On` or `<hrLabel>: Off` sets the state outright and the gated params are written as given; without the token the state is derived from whether a gated param has a value. A gate's `fmLineToken` next to `<hrLabel>: On` is consumed. |
| `fmLineBare`       | a labeled `namedCalc` or `boolean`                 | FileMaker draws the value unlabeled on its own line. A `namedCalc` is drawn after the step's other tokens and left out when empty (Get Folder Path's Dialog title and Default location: `Get Folder Path [ Allow Folder Creation ; $result ; "t" ; Get ( DocumentsPath ) ]`, FileMaker Pro 26.0.3). HR keeps the label. HR→XML reads the bare tokens left after the step's bare params as these params, in catalog order; an empty token keeps a param's slot. Fewer tokens than such params is FileMaker leaving an empty one out, which its line cannot place: the tokens fill the first params. A `boolean` is drawn in its own slot as its bare value, `On` / `Off` or its `hrEnumValues` label (`Set Layout Object Animation [ Off ]`, `Set Error Logging [ On ; Custom debug info: "dbg" ]`); HR→XML reads a bare token naming one of those values as the param when no `Label: value` token gave it one. |
| `fmLineSubscriptOf` | any param                                         | The param key of a sibling whose token FileMaker draws this value on, as a repetition subscript, nothing for 1 or empty (Get Folder Path's Repetition on its variable: `$result[2]`, `$result[$i]`). HR keeps this param labeled. HR→XML splits a trailing `[…]` off the sibling's token into this param when no labeled token gave it a value. |
| `fmLineEmptyAs`    | any                                               | What FileMaker's own line draws, after the param's label, when the value is empty or absent (Trigger Claris Connect Flow: `Flow: <unknown>`, and `JSON Data:` followed by two spaces). On an unlabeled param `""` draws an empty slot (Get File Exists: `[ ; Target: $t ]`). Only an HR form that mirrors FileMaker's line applies it; the lossless HR prints no token, and HR → XML reads FileMaker's spelling as the value (`<unknown>` as text, a blank calculation as none). Every HR → XML reader, these converters included, reads the placeholder of a calculation, a script or an `fmLineFileName` path back as empty (`Object Name: <Active Object>`, Perform Script's bare `<unknown>`, `Specified: From list`); a plain text value can hold the placeholder itself (Trigger Claris Connect Flow stores `<unknown>` as its Flow). On an `enum` the placeholder reads back as no value unless it spells one of the enum's own values or labels; with `omitWhenEmpty` nothing is written (Go to List of Records: `Animation: None`, where FileMaker writes no `<Animation>`). |
| `fmLineFileName`   | text                                              | FileMaker's own line draws this path list's first `;`-separated entry cut to the part after its last `/`, else after its first `:`, line breaks as spaces, and no token when nothing is left (Import Records: `“a.csv”` for `file:dir/a.csv` and for `file:a.csv;file:dir/b.csv`, nothing for `file:dir/;file:b.csv`). A line break does not separate entries: `file:a.csv` + `file:dir/b.csv` on two lines is one entry, drawn `“b.csv”`. Also what a group field's `fmLineDraw: "fileName"` cuts. The converters here have no line form and ignore it. |
| `fmLineListCountAs` | an `fmLineFileName` `text`                       | What FileMaker's own line draws in place of the path when the list holds two or more `;`-separated entries, `{n}` standing for their count (Send Mail's attachments: `2 Attachments` for `file:a.txt;file:dir/b.txt`, FileMaker Pro 26.0.3). A reader of FileMaker's own line should report the token rather than read it as another param's value: it names no path. The converters here have no line form and ignore it. |
| `fmLineCutEmptyAs` | an `fmLineFileName` `text`                         | What FileMaker's own line draws, in place of `fmLineEmptyAs`, for a path whose cut leaves nothing (`file:dir/`): `""` draws the label alone, or an unlabeled param's empty slot after its `fmLineLead` (Export Field Contents: `[ <Table Missing> ; ; Automatically open ; … ]`, Print PDF: `From: File ; ;`); Send Mail's attachment draws `“”`. Without it the path draws as an empty value (`fmLineEmptyAs`), and with neither nothing is drawn (Convert File). The converters here have no line form and ignore it. |
| `fmLineDrawEmpty`  | tableRef, `fieldOrVariable`                       | FileMaker's own line draws the label alone for a `<Table>` with no name or a `<Field>` with no table and no field, and nothing for no element (Import Records: `Table:  ;`, Fine-Tune Model: `Completion Field: ;`). The converters here have no line form; HR → XML reads a `fieldOrVariable`'s label alone as the empty reference `<Field table="" id="0" name=""/>`. |
| `fmLineCurly`      | `script`, label-less `tableOccurrence`            | FileMaker's own line draws the param's bare quoted name in curly quotes where HR writes straight ones (Perform Script: `“Sandbox”`, Fine-Tune Model's training table: `“Invoices”`, FileMaker Pro 26.0.3). The converters here have no line form and ignore it. |
| `fmLineDrawAbsent` | field                                             | FileMaker's own line draws the label alone when the step holds no `<Field>` for the param (Configure Machine Learning Model: `From: `); the empty reference still draws `<Table Missing>`. The converters here have no line form and ignore it. |
| `fmLineJoinAfter`  | any                                               | Param key of the sibling this value joins on FileMaker's own line, with `; ` instead of ` ; ` (Import Records: `Add; UTF-8`). The converters here have no line form and ignore it; an HR line splits on `;` either way. |
| `fmLineOnOff`      | a `flagStyle` `boolean` or `flagElement`          | FileMaker draws the flag labeled with its state on its own line, `<hrLabel>: On` when set and `<hrLabel>: Off` when clear, instead of the bare label only when set (Set AI Call Logging's `Verbose: Off`, FileMaker Pro 26.0.3). HR keeps the bare flag; HR→XML already reads the labeled spelling. Only an HR form that mirrors FileMaker's line applies it. |
| `fmLineTokenWhen`  | any                                               | What FileMaker's own line draws for the param instead of its usual token, by state. A list of conditions shaped like `fmLineHiddenWhen`'s, each with a `token` (`""` draws nothing). Entries naming the same `field` (or none) are a decision list: the first whose condition holds wins; the winners' tokens are drawn in list order. When no entry holds, the usual token is drawn. Send Mail: `SendViaSMTP` draws `Send via SMTP Server`, nothing when `SendViaOAuthAuthentication` is on, else `Send via E-mail Client`; `NoInteract` draws `No dialog` in either server mode, whatever its state. Append PDF / Open PDF: `PDFSaveType` `Target` draws `From: Source`. Insert File: `DialogOptions` draws `Insert` / `Reference`, `Display content` and `Compress when possible` / `Never compress` from its `Storage` `type`, `asFile` and `Compress` `type`. Perform Semantic Find: `Condition` type 0 draws the label alone, `Cosine similarity condition:` (FileMaker Pro 26.0.3); HR → XML reads the token of an entry naming the param itself back as that entry's first value. An entry may add `textFrom` (an `attrGroup` sibling), `textChild` (one of its `opaqueChildren`, `Element[attr=value]` to pick one by attribute) and `textDecode` (`countedUtf32be:N`: the hex text's 32-bit big-endian word N counts the UTF-32 code points after it): it then holds only while that stored string is not empty, and draws `token`, a space, then the string. Print: `Restore` draws `Restore: <printer>` from the `PrintSettings` `PlatformData` of type `PrNm` (`Restore:   ` for its one-space name, plain `Restore` for an empty one; FileMaker Pro 26.0.3). Only an HR form that mirrors FileMaker's line applies it. HR → XML also claims the token of an entry naming another param and leaves this param unread, since the token says nothing about its value (Send Mail's `No dialog`; a token behind the param's own label is read by that label), and reads a flag's `<token> <string>` for an entry with `textFrom` naming the flag itself as that entry's first value (Print's `Restore: HP LaserJet` is Restore on; the string is stored content no line can write). |
| `valueNeeds`       | `enum`                                            | Enum values that need a sibling stated: a list of `{values, param}`. While the enum holds one of `values` (its XML value, its `defaultValue` when the HR gives none) and the HR gives no value for `param`, HR → XML writes the step as given and warns. Import Records / Convert File: `XMLSource` needs a `Profile`, since FileMaker keeps `<DataSourceType value="XMLSource"/>` with no Profile, writes none and holds no XML source (FileMaker Pro 26.1.1, pasted and read back). A sibling that is not an `attrGroup` is written at its `defaultValue`, FileMaker's own for a new step, and the warning names it. Go to Portal Row: `ByCalculation` needs `NoInteract`, since a new step's dialog is On (unlike Go to Record/Request/Page), FileMaker's own line always draws `With dialog:` for it, and the dialog waits for someone to answer it (FileMaker Pro 26.1.1). |
| `fmLineLead`       | any                                               | A token FileMaker's own line draws just before this param's value when it holds one (Print PDF: `From: File ; “a.txt”`; with no path it draws `From: Source`, its `fmLineEmptyAs`; Perform Script's By name calculation, with `fmLineLabel: ""`: `Specified: By name ; "a" & "b"`). Only an HR form that mirrors FileMaker's line applies it; with `fmLineLabel: ""`, HR → XML reads the token after the lead as the value. |
| `fmLineLabel`      | `text`, `namedCalc`, `attrGroup` with `fmLineDraw` fields | The label FileMaker's own line draws before this value in place of `hrLabel`: `""` draws a labeled path bare (Send Mail's attachment path, drawn `“a.txt”`); a label draws the group's `fmLineDraw` fields behind it (Send Mail: `To: $to`). Only an HR form that mirrors FileMaker's line applies it. HR → XML: an `hrQuoted` `text` / `name` param with `""` and no `fmLineLead` is also read positionally, in its `hrSlot`, from a token that reads as quoted literal text and is not its `fmLineCutEmptyAs` (Send Mail's `“a.txt”`; a bare word or `“”` is left unplaced). |
| `fmLineLabelTight` | a labeled `namedCalc`                             | FileMaker's own line joins the label and the value with `:` and no space (Show Custom Dialog: `Close after (seconds):5`, FileMaker Pro 26.1.1). Only an HR form that mirrors FileMaker's line applies it; HR → XML reads the label with or without the space. |
| `unknownValueBlanks` | `enum` with an `xmlAttr`                          | FileMaker does not coerce a value outside `enumValues` to one of its choices, as it does for every other enum: it draws the menu blank (`Read from Data File [ … ; Read as: ]`), and copying that step crashes FileMaker (FileMaker Pro 26.0.3). The match is exact: `min` for `Min`, an empty value and the display label (`UTF-8` for `2`) all draw blank. Set on Loop's `FlushType` and the `DataSourceType` of Read from Data File and Write to Data File. A consumer that pastes XML refuses such a value before the paste. The converters here refuse it (HR → XML and SaXML → XML write a `[NOT CONVERTED: …]` comment step instead), and FMLint S016 fails it. |
| `absentValueBlanks` | an `unknownValueBlanks` `enum`                    | FileMaker also draws the menu blank when the element is missing altogether (`Read from Data File [ … ; Read as: ]`), and copying that step crashes FileMaker (FileMaker Pro 26.0.3); it does not fall back to the default as it does for Loop's `FlushType`. A consumer that pastes XML writes the element with `defaultValue` and says so, or refuses the XML. Set on the `DataSourceType` of Read from Data File and Write to Data File. HR → XML always writes the element; FMLint S016 fails XML without it. |

## Version data

`fmMin` records the first FileMaker version that has an item, and `fmMinSource` records how that is known.
The two keys always appear together, on four kinds of item:

| Item                         | Where the keys sit                                                                                         |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------- |
| a step                       | the step entry                                                                                             |
| a step option                | the parameter object (the element or attribute the parameter models was added in that version)             |
| one value of an `enum` param | the param's `fmMinValues` map, keyed by the XML value exactly as `enumValues` spells it                   |
| a calculation function       | the entry in `function-catalog.json` (see **The function catalog**); a `Get` selector is its own entry    |

The values below are illustrative, not data about a real step:

```json
{
  "name": "Example Step",
  "fmMin": "any",
  "fmMinSource": "measured",
  "params": [
    {
      "xmlElement": "Mode",
      "type": "enum",
      "hrLabel": "Mode",
      "fmMin": "21.0",
      "fmMinSource": "measured",
      "enumValues": ["Basic", "Extended"],
      "fmMinValues": { "Extended": { "fmMin": "22.0", "fmMinSource": "documented" } }
    }
  ]
}
```

Read: the step exists in every covered version, its `Mode` option from 21.0, and the `Extended` mode from 22.0.

**`fmMin` values.**

- A version: `"MAJOR"`, `"MAJOR.MINOR"` or `"MAJOR.MINOR.PATCH"`, one to three digits each, major not zero (`"21"`, `"21.0"`, `"22.0.2"`). The item exists in that FileMaker version and every later one.
- `"any"`: the item exists in every FileMaker version the version data covers, which is FileMaker Pro 19.6 and later.
  It says nothing about when the item was introduced.
- `"unknown"`: the item was looked at and its minimum is still undecided, or an earlier value was found wrong and withdrawn.
  `fmMinSource` says how that was concluded. A consumer reads it exactly as unknown; it is not malformed.
- Absent, on a step entry or a function entry: unknown. A consumer treats an unknown item as it would without version data.
- Absent, on a parameter object or for a value missing from `fmMinValues`: the option adds no minimum of its own and inherits the one above it (see **Combining**).

`"any"` is a value of its own rather than the oldest covered version (for example `"19.6"`), because a version would state that the item first appeared in that release.
That is false for nearly every item (`Abs` predates FileMaker 19 by decades), and it would refuse the item on any older FileMaker a consumer still meets.
It is a string rather than `null` or `""` so that "known, no minimum" cannot be confused with an absent key by a reader that tests for a value.
A minimum is never written as a negated list ("not in 19"): the data says where an item starts, and every later version is assumed to keep it, because FileMaker does not remove steps or functions.

**Correcting a value.**
Replace a wrong value with the right one, or with `"unknown"` when the right one is not known.
Never just delete the keys: a consumer that layers an updated catalog over an older copy keeps keys the update lacks, so a deleted value would survive there.

**`fmMinSource` values.**

| Value          | Meaning                                                                                                                       |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `"measured"`   | Observed on a running FileMaker: the item was tried on each installed version, and `fmMin` is derived from the oldest version that accepted it (see **Measured minimums**). |
| `"documented"` | Taken from Claris documentation (the "Originated in version" line of the help page, or the release notes), for an item that cannot be exercised directly, or that the documentation dates more finely or later than the measurement. |

**Measured minimums.**
A set of measured versions brackets each item's true first version: it lies after the newest version measured without the item and at or before the oldest version measured with it.
A measured `fmMin` names one value inside that bracket:

- the first shipped release of the earliest major measured to have the item, when no earlier measured version of that major lacked it (FileMaker Pro 20 first shipped as 20.1, so such a minimum is `"20.1"`, not `"20.0"`);
- otherwise the oldest version measured with it, as `MAJOR.MINOR` (or in full when the version measured without it has the same `MAJOR.MINOR`).

A `"documented"` value that falls inside the bracket refines the measurement and is kept when the data is measured again.
One outside the bracket is a disagreement between the documentation and FileMaker, and is recorded with its reason.

A step option (a parameter object) gets a measured minimum only from a read-back: its label is missing from the step FileMaker draws on every version measured below the minimum, and drawn on that version and every later one.
Where the option is an attribute, the copied-out XML corroborates the boundary: the attribute is missing below it and present on the newest version measured.
An option FileMaker draws on no measured version (a block's collapsed state, a hidden flag) has only the copied-out XML, and only a copy-out of a non-default value counts: paste the option set to a value other than its `defaultValue`, copy the step back out, and take the minimum as the one the bracket rules above give for the versions whose copy-out carries the attribute (dropped on every version measured below it, present on every version from the first one that has it, the newest included).
Present at another value than the one sent is still present: FileMaker has the option and normalized the value.
A copy-out of the option at its default value proves nothing, because FileMaker may omit a default.
An option the read-back cannot corroborate inherits the step's minimum.

**How a version check treats an option** (read only by a consumer that checks a script against a FileMaker version, never by the converters):

| Key | On | Meaning |
| --- | --- | --- |
| `fmMinOnOlder` | a param with `fmMin` | `"dropped"`: a FileMaker older than `fmMin` discards the option silently on paste and the step behaves the same (a block's collapsed state). A version check reports it as a warning, not a refusal. Absent: a version check refuses. |
| `fmGateWhen` | a param with version data | `{"param": "<sibling>", "values": ["…"]}`: the option counts as used only when the sibling param (named like `visibleWhen`: its `xmlElement`, or `wrapperElement` for a `namedCalc`) holds one of `values` (Send Mail's `OAuthProvider` only when `SendViaOAuthAuthentication` is `True`). Absent: the option counts whenever it is set. |

**Combining.**
A step option's minimum is the combination of the chain step → parameter → value:

1. The step's own `fmMin` is always part of the chain; absent there means unknown.
2. A parameter or value that declares `fmMin` adds it to the chain; one that declares nothing adds nothing (it inherits).
3. If every part of the chain is known, the option's minimum is the highest of them, with `"any"` lower than every version (all `"any"` means no minimum).
4. If any part is unknown (`"unknown"`, an absent step value, or malformed), the option's minimum is unknown, except that the option is certainly absent below the highest known part.

So a parameter never needs to repeat its step's minimum, and an option is never available on a version that lacks its step.

**Conformance.**

- `fmMinSource` is required whenever `fmMin` is present, and is absent otherwise.
- `fmMinValues` appears only on a parameter object, each entry is an object with both keys, and each key names a value in the param's `enumValues`.
- A malformed pair (wrong type, an unparseable version, a missing or unknown source) is a catalog defect.
  A consumer reads it as unknown and reports it; it never guesses a version.
- Version data never changes how a step converts between HR and XML.
  Converters ignore all three keys.

### The function catalog

`function-catalog.json` lists FileMaker's built-in calculation functions.
It is a JSON object:

| Key         | Type   | Meaning                                                                          |
| ----------- | ------ | -------------------------------------------------------------------------------- |
| `version`   | string | The FileMaker version the list was last reconciled against.                      |
| `functions` | array  | One entry per function, sorted by name without regard to case.                   |

Each entry:

| Key           | Type   | Required     | Meaning                                                                                                                      |
| ------------- | ------ | ------------ | ---------------------------------------------------------------------------------------------------------------------------- |
| `name`        | string | yes          | The function name, unique without regard to case. A `Get` selector is its own entry, named `Get(Selector)` with no spaces.   |
| `prototype`   | string | yes          | The call signature as Claris documents it (`Left ( text ; numberOfCharacters )`, `Get ( WindowUUID )`).                      |
| `fmMin`       | string | no           | As in **Version data**: the first FileMaker version that has the function or selector, `"any"` or `"unknown"`. Absent means unknown. |
| `fmMinSource` | string | with `fmMin` | `"measured"` or `"documented"`.                                                                                               |

An illustrative entry (not real data):

```json
{ "name": "ExampleFunction", "prototype": "ExampleFunction ( text )", "fmMin": "22.0", "fmMinSource": "documented" }
```

## Known inconsistencies (non-normative aliases)

The current catalog contains historical variants.
These are documented so consumers tolerate them; new and updated entries should converge on the canonical form.

- **`note` vs `notes`** — both appear as free-text annotation keys. **Canonical: `notes`.** Consumers should read both; authors should write `notes`.
- **`hrValues` vs `hrEnumValues`** — `hrValues` is a rare variant; **canonical: `hrEnumValues`** (XML→HR map) for label mapping, with `enumValues` for the value set.
- **`tableOccurrence` / `tableRef` / `tableReference`** — three type spellings for table references with the same `<Table>` shape. Consumers should treat them equivalently; no new spellings should be introduced.
- **`notesAnimation`** and other one-off step-level note keys — step-scoped free text; treat as `notes`-equivalent prose, not structured data.

A consumer encountering an **unknown** `type` or key MUST degrade gracefully: skip the parameter rather than fail the whole step.
This keeps the contract forward-compatible — new structured types can be introduced and older consumers keep working on the steps they understand.

## Changing this contract

1. The schema and the catalog change together; update this document in the same revision that introduces a new `type`, key, or grammar rule.
2. Keep the **neutrality rule** intact — describe the artifact, never a consumer.
3. Prefer migrating `complex` params to a structured type over adding new escape hatches.
4. Announce schema-affecting changes so downstream consumers can re-pin to the new revision.

## Related specs (same directory)

- `find-requests.md` — grammar for the `findRequests` `<Query>` subtree.
- `shared-enums.md`, `window-enums.md`, `animation-enums.md`, `language-enums.md` — enumerated value references shared across steps.
- `UPDATING_CATALOGS.md` — the maintenance workflow that keeps the catalog conformant to this contract.
