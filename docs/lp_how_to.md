# Longitudinal Profile: how to

Short guide for the Longitudinal Profile page. Last updated 2026-12-01.

## 1. Adjust the figure

- **Move an icon, label, legend or reference-line label:** drag it. A POI or bridge icon takes its
  labels with it. A leader line keeps the true chainage.
- **Move a POI or bridge along the river:** Ctrl+drag. Chainage snaps to whole metres.
- **Nudge:** select an item, then use the arrow keys (1 pt; Shift+arrow = 10 pt).
- **Select:** click. Ctrl+click adds to or removes from the selection.
- **Cancel a drag:** Esc.
- **Format:** double-click an item, or right-click it and choose Format.
- **Right-click menu:** Format, Reset position, Lock/Unlock, Hide, Thin chainage labels (when
  chainage labels are on), Reset layout (all positions), Show hidden items.
- **Undo / Redo:** Ctrl+Z / Ctrl+Y, or the Undo and Redo buttons.
- **Margins:** with automatic margins (the default) the page refits when the legend, titles or
  fonts change, so nothing is cut off. Dragging never refits.
- **Reset:** "Reset layout" puts all positions back; "Reset styles" puts all styles back.

## 2. The Format panel

- It sits to the right of the plot and is hidden at start, so the page has more room. Open it
  with the "Format panel" button, by double-clicking an item, or with right-click > Format...
- The line under the figure shows hints and what the last change was.
- **Element list:** every item on the figure, with Show and Lock columns.
- **Property editors:** colours, line types, widths, markers, legend text and order, axis titles,
  limits and ticks, fonts, icon size, line-area height and the page size and margins.
- **Remove this line:** shown for a freeboard or envelope line.
- **Lines...** button: add a freeboard or envelope line (see section 4).

## 3. Save and reuse

- **Set-up** (`*.lpsetup.json`): the reach, the scenario mapping, the bridges and POIs with their
  positions, the reference lines and the figure. Use "Save set-up..." and "Open set-up...". The
  save dialog opens in the folder holding the model results. A set-up whose result files are
  missing loads them again from the set-up.
- **Style** (`*.lpstyle.json`): the look only (colours, lines, fonts, legend, axes, page). Use
  "Styles..." > "Save current style as..." to keep the current look. Use "Styles..." > "Apply a
  style..." to apply one.
- **Styles folder:** a shared folder for house styles. Set it under "Styles..." >
  "Styles folder... (path)". The default is `%APPDATA%\MIKE_Analyzer\lp_templates`.
- **Batch style:** the "Style for batch" menu chooses the style that Batch applies to every reach.
  "(current figure)" uses the figure on screen.

## 4. Tables, Auto-arrange, levels, extra lines

**Bridge/POI tables (Import table... / Export table...)**
- Use an Excel (.xlsx) or CSV file with columns: Reach, Type, Name, Chainage (m). Optional:
  Note, Soffit, Deck. The Type is "bridge" for a bridge, or a POI type (town, kampung, road, poi).
- Import reads the table and adds its rows to the Setup and plot as follows:
  - Rows that name the current reach, and rows with an empty Reach, are added to the Setup and
    the plot. In path mode, only rows with an empty Reach are added.
  - Rows that name another reach are kept for Batch.
  - Batch gives every reach the rows that name it, whether or not "Apply the same
    bridges/settlements above to every reach" is ticked. Rows with an empty Reach follow that
    checkbox, like the Setup rows.
  - The imported table is saved in the set-up file.
- Export table writes the Setup's bridges and POIs, plus the imported rows kept for other
  reaches. Reach is the current reach (empty in path mode). Edit the file and import it again
  without losing rows.
- Importing a table again replaces the rows the last import added. Undo brings them back.
- Problem rows are skipped and listed in a message.

**Auto-arrange:** the "Auto-arrange" button moves crowded icons and labels apart. One Undo
reverts it. "Thin chainage labels" (right-click) hides labels that would overlap.

**Bridge soffit and deck levels:** in the Setup, each bridge row has "soffit" and "deck" fields
(metres). When both are set, the bridge is drawn as a deck block.

**Freeboard line:** "Lines..." > "Add freeboard line...". Choose a plotted series (for example
100 ARI), enter an offset in metres (for example 1.0) and an optional label. The line is drawn at
series + offset.

**Envelope line:** "Lines..." > "Add envelope line...". Tick at least two plotted series. The line
is the maximum of the ticked series at each chainage.

To remove a freeboard or envelope line, select it in the Format panel and use "Remove this line".
Undo restores it.

## 5. Put the figure in Word

- Use "Export figure..." at 300 dpi PNG, or export as PDF. The figure is at exactly the page size,
  24.5 x 13.0 cm by default.
- Insert the picture into Word at its own size, in a paragraph with **Single** line spacing.
  Word stretches a line that holds a picture when the spacing is 1.15 or 1.5, and the caption may
  then not fit on the page. This is Word behaviour, not something the app controls.

## 6. Batch

- "Batch" processes every reach in the model, and writes one PNG and one Excel file per reach.
- The figure that Batch uses is the current figure, or the style chosen in "Style for batch".
- Tick "Apply the same bridges/settlements above to every reach" to give every reach the same
  Setup rows. Imported table rows still go to the reach they name.
