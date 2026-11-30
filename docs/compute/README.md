# Compute request

- `AgentSec_Compute_Request.html` is the editable source.
- `AgentSec_Compute_Request.pdf` is the rendered three-page Letter PDF, prepared for Professor Barreto. It is a request, not an approved budget.

To re-render on Windows with Microsoft Edge (Chrome accepts the same flags), run this from the repository root:

```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --no-pdf-header-footer --user-data-dir="$env:TEMP\edge-pdf" --print-to-pdf="$PWD\docs\compute\AgentSec_Compute_Request.pdf" "file:///$($PWD -replace '\\','/')/docs/compute/AgentSec_Compute_Request.html"
```

Prices and specifications were checked on 30 November 2026. Azure prices come from the Azure Retail Prices API. AWS prices come from a secondary aggregator and are marked as such in the PDF. Recheck all prices before you submit.
