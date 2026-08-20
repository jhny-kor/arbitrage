# ArbiScope Design System

## 1. Atmosphere & Identity

ArbiScope feels like a quiet trading operations console: dense, calm, and cautious. The signature is guarded depth: dark layered surfaces, restrained status colors, and tabular numeric rhythm that keeps attention on market state rather than decoration.

## 2. Color

### Palette

| Role | Token | Light | Dark | Usage |
|---|---|---|---|---|
| Background/root | `--bg` | N/A | `#080b10` | Page base |
| Surface/default | `--surface` | N/A | `#10151d` | Panels and cards |
| Surface/strong | `--surface-strong` | N/A | `#151c27` | Buttons and raised controls |
| Surface/soft | `--surface-soft` | N/A | `#0c1118` | Inputs, nested rows |
| Border/default | `--border` | N/A | `#263241` | Controls and outlines |
| Border/subtle | `--border-soft` | N/A | `#1a2430` | Panels and dividers |
| Text/primary | `--text` | N/A | `#eef4fb` | Main copy and values |
| Text/secondary | `--muted` | N/A | `#96a4b7` | Labels and secondary text |
| Text/tertiary | `--faint` | N/A | `#647389` | Field labels and table headers |
| Status/success | `--emerald` | N/A | `#1fd18b` | Healthy, positive spread |
| Status/warning | `--amber` | N/A | `#f4b740` | Guarded or stale states |
| Status/error | `--red` | N/A | `#ff5b70` | Disabled, disconnected, error |
| Status/info | `--blue` | N/A | `#72a7ff` | Inventory and neutral info |

### Rules

- Dark mode is the only declared mode.
- Accent colors communicate status, not decoration.
- Soft alpha variants may exist only as paired `*-soft` status backgrounds.

## 3. Typography

### Scale

| Level | Size | Weight | Line Height | Tracking | Usage |
|---|---:|---:|---:|---:|---|
| H1 | 20px | 720 | 1.2 | 0 | Product title |
| Metric | 28px | 760 | 1.15 | 0 | Primary numeric cards |
| Value | 16px | 780 | 1.3 | 0 | Opportunity profit |
| Body | 13px | 400 | 1.45 | 0 | Tables and row content |
| Caption | 12px | 680 | 1.35 | 0 | Panel labels |
| Overline | 11px | 720 | 1.3 | 0 | Table headers and field labels |

### Font Stack

- Primary: `Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`
- Numeric: primary stack with `font-variant-numeric: tabular-nums`
- Serif: none

### Rules

- Letter spacing remains `0`; hierarchy comes from weight, size, and color.
- Numeric cells use tabular rhythm when values need comparison.

## 4. Spacing & Layout

### Base Unit

All spacing derives from a base of 4px.

| Token | Value | Usage |
|---|---:|---|
| `--space-1` | 4px | Tight state indicators |
| `--space-2` | 8px | Inline control gaps |
| `--space-3` | 12px | Row padding and compact cards |
| `--space-4` | 16px | Panel padding |
| `--space-5` | 20px | Page shell compact spacing |
| `--space-6` | 24px | Larger page padding |

### Grid

- Max content width: 1480px.
- Desktop grid: `minmax(0, 1fr) 360px`.
- Mobile collapses to one column.

### Rules

- Operational screens favor dense but readable rows.
- Cards use 6px radius and must not nest card shells inside card shells.

## 5. Components

### Panel

- Structure: `section.panel` with `.panel-head` and list/table body.
- Spacing: 16px padding, 14px head margin.
- States: static, loading via empty values, error via inline `.error-text`.
- Accessibility: use semantic `section` with concise labels.
- Motion: none by default.

### Strategy Row

- Structure: three-column row for label, value, secondary detail.
- Spacing: 10px gap.
- States: static read-only data.
- Accessibility: keep text short enough for the 360px sidebar.
- Motion: none.

## 6. Motion & Interaction

### Timing

| Type | Duration | Easing | Usage |
|---|---:|---|---|
| Micro | 120ms | ease-out | Button press and hover |
| Standard | 200ms | ease-in-out | Control transitions |

### Rules

- Use transform or opacity only for motion.
- Keyboard focus must remain visible on controls.
- No auto-running decorative animation in the dashboard.

## 7. Depth & Surface

### Strategy

Mixed: dark tonal shifts plus subtle borders and restrained shadows.

| Level | Value | Usage |
|---|---|---|
| Subtle border | `1px solid var(--border-soft)` | Panels and nested frames |
| Control border | `1px solid var(--border)` | Inputs and buttons |
| Panel shadow | `0 16px 48px rgba(0, 0, 0, 0.26)` | Top-level panels |

### Rules

- Depth must support scan hierarchy.
- Avoid decorative floating sections and nested card shells.
