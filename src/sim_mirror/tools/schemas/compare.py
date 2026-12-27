# SPDX-License-Identifier: Apache-2.0
"""`sim_compare`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.recordings import LABEL_LENGTH as RECORDING_LABEL_LENGTH
from sim_mirror.perception.compare import THRESHOLD_BOUNDS as COMPARE_THRESHOLD
from sim_mirror.perception.compare import TOLERANCE_BOUNDS as COMPARE_TOLERANCE
from sim_mirror.tools.schemas.common import REGION, Schema, schema
from sim_mirror.tools.schemas.screenshot import SAVE_TO_MAX

#: `sim_compare`'s bounds: masks, the screenshot's width, and a saved image's pixels per point.
COMPARE_MASKS_MAX = 8
COMPARE_WIDTH = (160, 1200)
COMPARE_SCALE = (0.25, 4.0)
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Compare the screen -- or a region of it, or a saved image -- with a reference picture: a baseline you "
    "saved, or a design exported as a PNG or a JPEG. Both are brought to the points the compared picture shows, "
    "masks leave parts out (a clock, a caret: refs or {x, y, w, h}), and a pixel differs where the colour "
    "difference (ΔE) is over tolerance (default 6). Answers pass or fail -- the share of pixels that differ "
    "against threshold_pct (default 0.01) -- the largest difference, and boxes in points around each area that "
    "differs; a reference of another shape fails, not compared. A failed comparison is an error. A picture of "
    "the reference, the screen and a heat map of the differences, side by side, is kept in the recording "
    "folder's compare folder; return_image shows it. save_baseline: true saves the screen (or region) as the "
    "reference instead -- refused when one is there, unless overwrite: true. Files are read and saved only "
    "where sim_screenshot may save.",
    schema(
        {
            "reference": {
                "type": "string",
                "maxLength": SAVE_TO_MAX,
                "description": "the picture to compare with: a .png or .jpg path in your folder, another "
                "checkout of its repository, or the recording folder (.png when it has no ending)",
            },
            "save_baseline": {"type": "boolean", "description": "save the screen as the reference, not compare"},
            "overwrite": {
                "type": "boolean",
                "description": "with save_baseline: replace a reference already there",
            },
            "image": {
                "type": "string",
                "maxLength": SAVE_TO_MAX,
                "description": "compare this saved picture rather than the screen",
            },
            "scale": {
                "type": "number",
                "minimum": COMPARE_SCALE[0],
                "maximum": COMPARE_SCALE[1],
                "description": "a saved image's pixels per point, for its masks and boxes (default 1)",
            },
            "region": {
                **REGION,
                "description": "compare only this part of the screen, as sim_screenshot takes it",
            },
            "mask": {
                "type": "array",
                "maxItems": COMPARE_MASKS_MAX,
                "items": REGION,
                "description": 'parts left out, in the screen\'s points: refs, {"view": ref} or {x, y, w, h}',
            },
            "tolerance": {
                "type": "number",
                "minimum": COMPARE_TOLERANCE[0],
                "maximum": COMPARE_TOLERANCE[1],
                "description": "the colour difference (ΔE76) above which a pixel differs (default 6)",
            },
            "threshold_pct": {
                "type": "number",
                "minimum": COMPARE_THRESHOLD[0],
                "maximum": COMPARE_THRESHOLD[1],
                "description": "the share of pixels, in percent, that may differ and still pass (default 0.01)",
            },
            "width": {
                "type": "integer",
                "minimum": COMPARE_WIDTH[0],
                "maximum": COMPARE_WIDTH[1],
                "description": "the screenshot's width in pixels before it is brought to points (default 800)",
            },
            "label": {
                "type": "string",
                "minLength": 1,
                "maxLength": RECORDING_LABEL_LENGTH,
                "description": "joined into the evidence's file names, as letters, digits and dashes",
            },
            "return_image": {"type": "boolean", "description": "also show the side-by-side picture"},
        },
        required=("reference",),
    ),
)
