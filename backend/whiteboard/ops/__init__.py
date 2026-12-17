"""One module per command category from the whiteboard command sheet.

Importing this package registers every operation in
:data:`whiteboard.registry.OPERATIONS`.
"""

from backend.whiteboard.ops import (  # noqa: F401
    agents,
    arrows,
    bases,
    batch,
    blocks,
    boardfile,
    code,
    contexts,
    diagram,
    endpoints,
    english,
    flows,
    health,
    history,
    layers,
    legibility,
    library,
    live,
    logs,
    notes,
    outline,
    overlay_propose,
    overlays,
    placement,
    plo,
    sketch,
    project,
    readable,
    tasks,
    routes,
    style,
    outside_apis,
    templates,
    trace,
    view,
    views,
)
