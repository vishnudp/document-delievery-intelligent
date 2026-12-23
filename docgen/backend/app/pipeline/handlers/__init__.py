from collections.abc import Awaitable, Callable

from app.pipeline.context import StageContext, StageOutcome
from app.pipeline.handlers import (stage01_workspace, stage02_import, stage03_resolve, stage04_actions,
                                   stage05_documents, stage06_sources, stage07_gate_a, stage08_extract,
                                   stage09_requirements, stage10_gate_b, stage11_analysis, stage12_gate_c,
                                   stage13_generate, stage14_validate,
                                   stage15_gate_d, stage16_preview, stage17_publish, stage18_complete,
                                   stage19_monitor)

HANDLERS: dict[int, Callable[[StageContext], Awaitable[StageOutcome]]] = {
    1: stage01_workspace.run,
    2: stage02_import.run,
    3: stage03_resolve.run,
    4: stage04_actions.run,
    5: stage05_documents.run,
    6: stage06_sources.run,
    7: stage07_gate_a.run,
    8: stage08_extract.run,
    9: stage09_requirements.run,
    10: stage10_gate_b.run,
    11: stage11_analysis.run,
    12: stage12_gate_c.run,
    13: stage13_generate.run,
    14: stage14_validate.run,
    15: stage15_gate_d.run,
    16: stage16_preview.run,
    17: stage17_publish.run,
    18: stage18_complete.run,
    19: stage19_monitor.run,
}
