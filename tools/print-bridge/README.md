# CarbonCraft Office Print Bridge

Print Shiprocket shipping labels on the **office printer** straight from the
dashboard — and trigger it from **anywhere**. An agent clicks **Print label** on a
shipment; the label comes out of the office printer.

## How it works (and why it's safe)

The office PC never accepts incoming connections. Instead this little program
makes **outbound-only** HTTPS calls to the CarbonCraft backend:

```
Agent clicks "Print label" (anywhere)
        │
        ▼
  Backend queues a print job
        │   ▲ (this bridge polls every few seconds)
        ▼   │
  Office PC bridge  ──►  downloads the label PDF from the backend
        │                (never talks to Shiprocket directly)
        ▼
  Office printer  🖨️  → label prints
        │
        ▼
  Bridge reports "printed" → dashboard shows the status
```

Nothing on your office network is exposed to the internet. The bridge
authenticates with a secret token and verifies the server's TLS certificate.
Downloaded PDFs are deleted right after each print.

The PC can be **off** — jobs simply wait in the queue and print when the PC and
bridge come back online.

---

## One-time setup (≈15 minutes)

### 1. Install Python 3
Download from <https://www.python.org/downloads/> and during install **tick
"Add Python to PATH"**. Verify in a Command Prompt:
```
python --version
```

### 2. Get SumatraPDF (free, for silent printing)
Download the **portable 64-bit** build from
<https://www.sumatrapdfreader.org/download-free-pdf-viewer> and save
`SumatraPDF.exe` **into this folder** (next to `print_bridge.py`).
(Or put it anywhere and set `sumatra_path` in `config.ini`.)

### 3. Configure
Copy `config.example.ini` to `config.ini` and edit it:

- **`token`** — the `PRINT_BRIDGE_TOKEN` value from the server (ask the admin, or
  read it from `/opt/carboncraft/.env`). Must match exactly.
- **`printer_name`** — the exact Windows printer name. List your printers with:
  ```
  powershell "Get-Printer | Select-Object Name"
  ```
  Leave blank to use the default printer.
- **`print_settings`** — `fit` is a good default for an A4 printer. For a 4×6
  thermal label printer use `noscale`. (We'll fine-tune this once we confirm your
  printer model.)

Do a one-time test print of any PDF from the printer normally, so you know the
printer works and is set as expected.

### 4. Run it
- **Try it once:** double-click **`start-bridge.bat`**. A window opens and logs
  `Print bridge started…`. In the dashboard, the Logistics page should now show
  **Printer online**.
- **Make it automatic:** double-click **`install-task.bat`** once. The bridge will
  then start by itself every time you log in (no window). Remove with:
  ```
  schtasks /Delete /TN "CarbonCraftPrintBridge" /F
  ```

---

## Daily use
1. Turn on the office PC (and the printer). The bridge auto-starts (if you ran
   `install-task.bat`).
2. In the dashboard, click **Print label** on a shipment, or select several on the
   **Logistics** page and click **Print labels**.
3. Labels print on the office printer. The dashboard shows
   *Queued → Printing → Printed* (or *Print failed* with a reason).

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard shows **Printer offline** | The PC is off or the bridge isn't running. Turn on the PC / run `start-bridge.bat`. |
| Log shows **Unauthorized (401)** | `token` in `config.ini` doesn't match the server's `PRINT_BRIDGE_TOKEN`. Fix and restart. |
| **SumatraPDF.exe not found** | Put `SumatraPDF.exe` in this folder, or set `sumatra_path` in `config.ini`. |
| Nothing prints, no error | Wrong `printer_name`. Re-check with `Get-Printer`. Try a manual test print. |
| **could not fetch label** | The shipment has no AWB/label yet — create the shipment first. |
| Label is too small/large | Adjust `print_settings` (`fit`, `noscale`, `paper=A6,fit`, …). |

**Logs** are in the `logs/` folder (`print-bridge.log`, rotated).

---

## What runs where
- **This folder** runs on the **office PC**.
- The backend endpoints it calls live under `/api/v1/bridge/*` and require the
  shared token. They are the *only* thing the bridge talks to.

> This PC has Claude Code installed — you can ask it to do the steps above
> (download SumatraPDF, fill `config.ini`, run `install-task.bat`) for you.
