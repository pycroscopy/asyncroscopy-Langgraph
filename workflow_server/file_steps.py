"""Steps that write files on this computer. They run in the workflow server, never in an exported skill file."""

import tempfile
import uuid
from pathlib import Path

import numpy as np

from .roles import number, text
from .steps import Outputs, image, pixels, step


@step(
    "save_image",
    "Save an image as a .npy file on this computer and give its path, for an analysis tool that reads files, "
    "such as pyTEMlib's dataset input. The tool must run on this computer to read it.",
    {"image": image()},
    {"file": text("path of the saved .npy file")},
)
def save_image(
    image: np.ndarray, folder: Path = Path(tempfile.gettempdir()) / "workflow_server_images"
) -> Outputs:
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{uuid.uuid4().hex}.npy"
    np.save(file, pixels(image), allow_pickle=False)
    return {"file": str(file)}


@step(
    "save_spectrum",
    "Save a spectrum as a two-column .csv file (energy in eV, counts) on this computer and give its path, for an analysis "
    "tool that reads files, such as pyTEMlib's EDS tools. The tool must run on this computer to read it.",
    {
        "counts": {
            "type": "array",
            "unit": "counts",
            "doc": "one value per channel: the counts output of acquire.spectrum",
        },
        "channel_ev": number("eV", "width of one channel", min=1e-6),
        "offset_ev": number("eV", "energy of channel 0"),
    },
    {"file": text("path of the saved .csv file")},
)
def save_spectrum(
    counts: np.ndarray,
    channel_ev: float,
    offset_ev: float,
    folder: Path = Path(tempfile.gettempdir()) / "workflow_server_spectra",
) -> Outputs:
    values = np.asarray(counts, dtype=float)
    if values.ndim != 1 or values.size < 3:
        raise ValueError("this step needs one spectrum with at least three channels")
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{uuid.uuid4().hex}.csv"
    np.savetxt(
        file,
        np.column_stack([offset_ev + channel_ev * np.arange(values.size), values]),
        delimiter=",",
        header="energy_ev,counts",
    )
    return {"file": str(file)}
