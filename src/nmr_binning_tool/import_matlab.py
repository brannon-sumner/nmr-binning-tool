# Copyright (c) 2026 Your Name
# Licensed under the MIT License. See LICENSE file in the project root.

"""
MATLAB dataset importer
=======================

Reads an NMR dataset saved as a MATLAB ``.mat`` file and converts it into the
Python objects used by the rest of the application.

Expected layout of the ``.mat`` file
------------------------------------
All keys are optional except that *some* spectrum source must exist; if none
is found, the result contains zero spectra.

``bins`` / ``bins_old``
    Arrays of shape ``n x 2`` where each row is ``[max_ppm, min_ppm]``.
    ``bins_old`` is an older bin set that the user may choose instead of
    ``bins`` when both are present.  Because the file is read with
    ``squeeze_me=True``, a file containing exactly one bin arrives as a 1-D
    array of length 2, which is read as a single bin.

``UseAligned``
    Scalar flag that selects which spectrum struct is preferred:
    ``False`` prefers ``Data``, anything else prefers ``Data2``.  If the
    preferred struct is missing, the other one is used.  Outside of this
    struct choice, the meaning of the flag is not determined by this module.

``Data`` / ``Data2``
    MATLAB structs.  The chosen struct is read as follows:

    * ``x_scale`` supplies the ppm axis.
    * Every other field that converts to a 1-D numeric array becomes one
      spectrum, named after its field.  Fields are read in the order
      ``dir()`` returns them (alphabetical).
    * Fields that are not numeric, or are not 1-D, are skipped.
    * ``All_Spectra`` is skipped.  This loader does not read it.

If neither struct exists, every top-level 1-D variable with more than one
element is treated as a spectrum and named after its variable.

Spectra are not resampled or length-checked against ``x_scale``.  All spectra
must have the same length, or ``np.vstack`` raises ``ValueError``.

Example
-------
::

    from nmr_binning_tool.import_matlab import load_matlab_database

    (ppm, spectra, names, bins, bins_old, has_bins_old,
     use_aligned, save_payload) = load_matlab_database("mydata.mat")
"""

import numpy as np
from scipy.io import loadmat

# Struct fields that are never treated as spectra.  x_scale is the ppm axis,
# and All_Spectra is ignored (see the module docstring).
_SKIPPED_STRUCT_FIELDS = ('x_scale', 'All_Spectra')


def _report(progress_callback, message, console_message=None):
    """Send a status message to the GUI callback, or print it when there is none.

    The GUI passes a callback from a worker thread, so the console is only
    used when no callback is given.  ``console_message`` overrides the default
    console text when the two should differ.
    """
    if progress_callback:
        progress_callback(message)
    else:
        print(console_message if console_message is not None
              else f"[import_matlab] {message}")


def _parse_bins(raw):
    """Convert a raw bins variable into a list of ``(max_ppm, min_ppm)`` tuples.

    An empty array gives an empty list. A single bin, which ``squeeze_me=True``
    flattens to a length-2 array, gives a one-item list. Any other shape that is
    not ``n x 2`` raises ``ValueError``.
    """
    arr = np.array(raw)
    if arr.ndim == 2 and arr.shape[1] == 2:
        return [(float(row[0]), float(row[1])) for row in arr]
    if arr.ndim == 1 and arr.size == 2:
        return [(float(arr[0]), float(arr[1]))]
    if arr.size == 0:
        return []
    raise ValueError('Unexpected bins format in MAT file')


def _read_bins(data, name, progress_callback):
    """Parse the bin variable ``name`` if present.

    Returns ``None`` when the variable is absent.  This lets the caller tell
    "present but empty" (``[]``) apart from "absent" (``None``).
    """
    if name not in data:
        return None
    _report(progress_callback, f"found '{name}' variable")
    return _parse_bins(data[name])


def _choose_struct(data, use_aligned):
    """Return the name of the spectrum struct to read, or ``None``.

    ``use_aligned is False`` prefers ``Data``.  Any other value, including
    ``None`` when the flag is missing, prefers ``Data2``.  The preferred struct
    is used if present, otherwise the other one.
    """
    candidates = ('Data', 'Data2') if use_aligned is False else ('Data2', 'Data')
    return next((name for name in candidates if name in data), None)


def load_matlab_database(path: str, progress_callback=None):
    """Read a MATLAB ``.mat`` file and extract its spectra, bins and metadata.

    Parameters
    ----------
    path : str
        Filesystem path to the ``.mat`` file.
    progress_callback : callable, optional
        Called with a short status string at each step.  The GUI uses this to
        update a progress dialog.  When it is given, nothing is printed.  When
        it is ``None``, the same messages are printed to stdout.

    Returns
    -------
    ppm : np.ndarray or None
        ``x_scale`` as a float array.  ``None`` if the struct has no
        ``x_scale`` field (also ``None`` when no struct was found).
    spectra : np.ndarray
        Shape ``(n_spectra, len(ppm))``.  Shape ``(0, 0)`` if no spectra
        were found.
    names : list[str]
        Name of each spectrum row, in the same order as ``spectra``.
    bins : list[tuple[float, float]]
        ``(max_ppm, min_ppm)`` pairs from ``bins``, or ``[]`` if absent.
    bins_old : list[tuple[float, float]]
        Pairs from ``bins_old``, or ``[]`` if absent.
    has_bins_old : bool
        ``True`` if a ``bins_old`` variable exists, even when it is empty.
    use_aligned : bool or None
        Value of ``UseAligned``, or ``None`` if the variable is missing.
    save_payload : dict
        Every variable in the file except MATLAB metadata (keys starting with
        ``__``).  The save routine reuses this to write back data it did not
        change, so the file does not need to be read again.
    """
    _report(progress_callback, f"loading file {path}")
    data = loadmat(path, struct_as_record=False, squeeze_me=True)
    _report(progress_callback, "file loaded",
            console_message=f"[import_matlab] file loaded, keys: {list(data.keys())}")

    # Bins are read before spectra so the progress messages appear in file order.
    bins = _read_bins(data, 'bins', progress_callback) or []
    bins_old_raw = _read_bins(data, 'bins_old', progress_callback)
    has_bins_old = bins_old_raw is not None
    bins_old = bins_old_raw or []
    _report(progress_callback,
            f"bins loaded ({len(bins)}), bins_old loaded ({len(bins_old)})",
            console_message=f"[import_matlab] bins loaded: {len(bins)}, "
                            f"bins_old loaded: {len(bins_old)}")

    save_payload = {k: v for k, v in data.items() if not k.startswith('__')}

    # UseAligned may be a 1-element array, a bool, or missing.  Only the
    # element value is needed, so a scalar extraction is sufficient.
    use_aligned = None
    if 'UseAligned' in data:
        raw_use_aligned = np.asarray(data['UseAligned']).squeeze()
        if raw_use_aligned.size == 1:
            use_aligned = bool(raw_use_aligned.item())
        _report(progress_callback, f"UseAligned = {use_aligned}")

    ppm = None
    spectra_list = []
    names = []

    struct_name = _choose_struct(data, use_aligned)
    if struct_name is not None:
        _report(progress_callback, f"found '{struct_name}' struct")
        data_struct = data[struct_name]

        if hasattr(data_struct, 'x_scale'):
            _report(progress_callback, "extracting x_scale")
            ppm = np.array(data_struct.x_scale, dtype=float)

        _report(progress_callback, f"iterating {struct_name} attributes")
        for field in dir(data_struct):
            if field.startswith('_') or field in _SKIPPED_STRUCT_FIELDS:
                continue
            value = getattr(data_struct, field)
            try:
                arr = np.array(value, dtype=float)
            except (ValueError, TypeError):
                # Non-numeric fields, such as sample name strings, are not spectra.
                continue
            if arr.ndim == 1:
                _report(progress_callback, f"found spectrum field '{field}'")
                spectra_list.append(arr)
                names.append(field)
    else:
        _report(progress_callback,
                "no Data/Data2 struct, scanning top-level variables")
        for key, value in data.items():
            if key.startswith('__'):
                continue
            arr = np.array(value)
            # size > 1 excludes scalars such as UseAligned, which are not spectra.
            if arr.ndim == 1 and arr.size > 1:
                _report(progress_callback,
                        f"using top-level variable '{key}' as spectrum")
                spectra_list.append(arr.astype(float))
                names.append(key)

    spectra = np.vstack(spectra_list) if spectra_list else np.zeros((0, 0))
    return ppm, spectra, names, bins, bins_old, has_bins_old, use_aligned, save_payload
