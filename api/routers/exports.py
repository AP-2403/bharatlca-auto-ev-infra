"""Downloads of the released data in other tools' formats (the PCF summaries are with the calculator,
api/routers/engine.py)."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response

router = APIRouter()


@router.get("/export/openlca")
def export_openlca():
    """openLCA JSON-LD zip of the current release (exports/openlca.py)."""
    from exports import openlca
    return Response(openlca.export_zip(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="bharatlca-auto-openlca.zip"'})
