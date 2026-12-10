# Copyright (c) 2026 Your Name
# Licensed under the MIT License. See LICENSE file in the project root.

"""
Core bin data model.

This module defines :class:`BinModel`, the single source of truth for the
NMR bins shown on the plot. It holds the bin list, the undo/redo history, and
the logic that writes bins to CSV and MATLAB files.

Views (``nmr_ui`` and ``control_panel``) observe the Qt signals emitted here.
Two code paths write to ``bins`` directly and therefore skip the history
stacks: live drags in ``nmr_ui`` and dataset loading in ``main``.
"""

import csv
import os
from html import escape

import numpy as np
from pyqtgraph.Qt import QtWidgets, QtCore

from nmr_binning_tool.citation import CITATION_HTML


class BinModel(QtCore.QObject):
    """
    Data model for NMR bins, with undo/redo history and file saving.

    Bins are stored as ``(a, b)`` tuples of ppm values. The order inside a
    tuple is not guaranteed. ``add_bin`` stores ``(max, min)``, while other
    paths store the order the user dragged. Code that needs a canonical order
    must normalise with min/max (see :meth:`_normalise`).

    History scheme
    --------------
    Undo and redo are snapshot-based. Each history entry is a full copy of
    ``bins``. A change pushes the previous state onto ``undo_stack`` through
    :meth:`_record_state`, which also clears ``redo_stack``. ``undo`` and
    ``redo`` move snapshots between the two stacks.

    Signals
    -------
    bins_changed
        Emitted after any change to ``bins``, including undo/redo.
    history_changed
        Emitted whenever either history stack changes.
    """

    bins_changed = QtCore.pyqtSignal()
    history_changed = QtCore.pyqtSignal()

    def __init__(self, ppm):
        """
        Parameters
        ----------
        ppm : np.ndarray
            ppm axis of the current dataset. It is stored for callers, but
            the model itself never reads it.
        """
        super().__init__()
        self.ppm = ppm
        self.bins = []
        self.undo_stack = []
        self.redo_stack = []
        # True when bins differ from the last save or file load.
        self.unsaved_changes = False
        # Source file and MAT variables of the loaded dataset. When a save
        # targets a file that does not exist yet, the payload is used as the
        # base so the dataset's other variables are kept.
        self.loaded_mat_path = None
        self.loaded_mat_payload = None

    def set_loaded_mat_payload(self, path, payload):
        """
        Store the loaded dataset's file path and MAT variables.

        Parameters
        ----------
        path : str or None
            Path of the loaded ``.mat`` file. Used as the default save location.
        payload : dict or None
            MAT variables from the loaded file. Copied, so later changes to the
            caller's dict do not leak in. Non-dict values are discarded.
        """
        self.loaded_mat_path = path
        self.loaded_mat_payload = dict(payload) if isinstance(payload, dict) else None

    # ------------------------------------------------------------------
    # History

    def _record_state(self, state=None):
        """
        Push a snapshot onto the undo stack and clear the redo stack.

        Parameters
        ----------
        state : list, optional
            Bin list to record. Defaults to the current bins. An explicit
            state is needed when the snapshot must come from before a live
            drag mutated ``bins`` in place.

        Emits history_changed.
        """
        if state is None:
            state = self.get_state()
        # Copy the list so later in-place edits to bins cannot change the snapshot.
        self.undo_stack.append(list(state))
        self.redo_stack.clear()
        self.history_changed.emit()

    def _step_history(self, source, target):
        """
        Move one snapshot from ``source`` to ``target`` and restore it.

        The current state is pushed onto ``target`` before restoring, so the
        step can be reversed.

        Parameters
        ----------
        source, target : list
            Either ``undo_stack`` or ``redo_stack``. The two arguments are
            swapped between undo and redo.

        Emits bins_changed (through restore_state) and history_changed.
        """
        target.append(self.get_state())
        self.restore_state(source.pop())
        self.history_changed.emit()

    def undo(self):
        """Revert the most recent recorded change. Does nothing if there is none."""
        if self.undo_stack:
            self._step_history(self.undo_stack, self.redo_stack)

    def redo(self):
        """Re-apply the most recently undone change. Does nothing if there is none."""
        if self.redo_stack:
            self._step_history(self.redo_stack, self.undo_stack)

    # ------------------------------------------------------------------
    # Bin operations

    @staticmethod
    def _normalise(a, b):
        """Return ``(low, high)`` for two edge values given in either order."""
        return min(a, b), max(a, b)

    def add_bin(self, start, stop, record=True):
        """
        Add a bin spanning ``start`` to ``stop`` (ppm, either order).

        The new bin is clipped so it never overlaps an existing bin: an
        endpoint that falls inside an existing bin moves to that bin's edge.
        A bin with zero width after clipping is rejected.

        Parameters
        ----------
        start, stop : float
            Bin edges in ppm.
        record : bool
            If True, push an undo snapshot before adding. Pass False for bins
            created during loading or setup, which should not be undoable.

        Returns
        -------
        tuple or None
            ``(right, left)`` on success, which is the order stored in
            ``bins``. ``None`` if the bin collapsed to zero width. Emits
            bins_changed on success.
        """
        left, right = self._normalise(start, stop)

        # Clip against existing bins. The order of these checks matters
        # because each one updates left or right for the next check.
        for bin_start, bin_stop in self.bins:
            s, e = self._normalise(bin_start, bin_stop)
            if s <= left <= e:
                left = e
            if s <= right <= e:
                right = s

        if abs(left - right) < 1e-5:
            return None

        if record:
            self._record_state()

        self.bins.append((right, left))
        self.unsaved_changes = True
        self.bins_changed.emit()
        return (right, left)

    def update_bin(self, index, start, stop, record=True):
        """
        Replace the bin at ``index`` with ``(start, stop)``.

        No overlap resolution is done here. The caller is responsible for it;
        the drag code in ``nmr_ui`` does this before calling.

        Parameters
        ----------
        index : int
            Position in ``bins``. Out-of-range values are ignored.
        start, stop : float
            New edges, stored as given.
        record : bool
            If True, push an undo snapshot before the change.

        Returns
        -------
        bool
            True if the bin was updated, False if the index was out of range.
            Emits bins_changed on success.
        """
        if not 0 <= index < len(self.bins):
            return False

        if record:
            self._record_state()

        self.bins[index] = (start, stop)
        self.unsaved_changes = True
        self.bins_changed.emit()
        return True

    def delete_bin_at(self, x):
        """
        Delete the first bin whose span contains ``x``.

        Always records an undo snapshot and emits bins_changed when a bin is
        removed.

        Parameters
        ----------
        x : float
            Position in ppm.

        Returns
        -------
        bool
            True if a bin was deleted, False if none contains ``x``.
        """
        for i, (start, stop) in enumerate(self.bins):
            low, high = self._normalise(start, stop)
            if low <= x <= high:
                self._record_state()
                del self.bins[i]
                self.unsaved_changes = True
                self.bins_changed.emit()
                return True
        return False

    def clear_all_bins(self):
        """Remove every bin. Records undo and emits bins_changed if any bins existed."""
        if self.bins:
            self._record_state()
            self.bins = []
            self.unsaved_changes = True
            self.bins_changed.emit()

    def get_state(self):
        """Return a copy of the current bin list, suitable for a history snapshot."""
        return list(self.bins)

    def restore_state(self, state):
        """
        Replace all bins with a copy of ``state``.

        Marks the model as unsaved, since a restored state may differ from the
        last save. Emits bins_changed.
        """
        self.bins = list(state)
        self.unsaved_changes = True
        self.bins_changed.emit()

    def _find_overlapping_bin_pairs(self):
        """
        Return index pairs ``(i, j)`` of bins that overlap.

        Bins whose edges only touch (within 1e-9 ppm) are not counted. Bins
        are swept in order of left edge. Once a later bin starts at or after
        the current bin's right edge, no further bins can overlap it, so the
        inner loop stops early.
        """
        overlaps = []
        intervals = []
        for idx, (start, stop) in enumerate(self.bins):
            low, high = self._normalise(start, stop)
            intervals.append((low, high, idx))
        intervals.sort(key=lambda x: x[0])

        eps = 1e-9
        for i in range(len(intervals)):
            left_i, right_i, idx_i = intervals[i]
            for j in range(i + 1, len(intervals)):
                left_j, right_j, idx_j = intervals[j]
                if left_j >= right_i - eps:
                    break
                if left_i < right_j - eps and right_i > left_j + eps:
                    overlaps.append((idx_i, idx_j))
        return overlaps

    # ------------------------------------------------------------------
    # Export helpers

    def _sorted_max_min_rows(self):
        """
        Return the bins as ``[max_ppm, min_ppm]`` lists, sorted high to low.

        This is the canonical ordering for the MATLAB ``bins`` variable.
        """
        rows = []
        for start, stop in self.bins:
            low, high = self._normalise(start, stop)
            rows.append([high, low])
        return sorted(rows, key=lambda r: r[0], reverse=True)

    def _bins_as_matlab_array(self):
        """
        Return the bins as an ``(N, 2)`` float64 array of ``[max, min]`` rows.

        An empty bin list gives a ``(0, 2)`` array. Without this, numpy would
        produce an invalid ``(0,)`` array.
        """
        rows = self._sorted_max_min_rows()
        if not rows:
            return np.zeros((0, 2), dtype=np.float64)
        return np.array(rows, dtype=np.float64)

    @staticmethod
    def _ask_save_path(title, default_name, file_filter, extension):
        """
        Show a save dialog and return the chosen path with ``extension`` added.

        Parameters
        ----------
        title : str
            Dialog window title.
        default_name : str
            Pre-filled file name or path.
        file_filter : str
            Qt file filter string.
        extension : str
            Required extension, including the dot. It is appended when the
            user types a name without it.

        Returns
        -------
        str or None
            The chosen path, or None if the dialog was cancelled.
        """
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            None, title, default_name, file_filter
        )
        if not filename:
            return None
        if not filename.lower().endswith(extension):
            filename += extension
        return filename

    # ------------------------------------------------------------------
    # Save

    def save_bins(self):
        """
        Save the bins to a MATLAB ``.mat`` file and a companion ``bins.csv``.

        Steps
        -----
        1. Ask for the ``.mat`` path. The default is the loaded dataset's path.
        2. Warn if any bins overlap. The user may still choose to save.
        3. Write ``bins.csv`` in the same folder. Rows are ``[start, stop]``
           exactly as stored, not normalised or sorted.
        4. Write the ``.mat`` file. The ``bins`` variable becomes an (N, 2)
           array of ``[max, min]`` rows, sorted high to low. An existing
           ``bins`` variable is renamed to ``bins_old``. All other variables
           are kept from the existing file, or from the loaded dataset if the
           file is new.

        On success, unsaved_changes is cleared and ``loaded_mat_path`` is set
        to the saved file. On failure, the CSV may already have been written,
        but the model state is left unchanged.

        scipy is imported here instead of at module level, so the rest of the
        application still runs without it. A missing scipy shows an error.
        """
        try:
            from scipy.io import loadmat, savemat
        except ImportError:
            QtWidgets.QMessageBox.critical(
                None, "scipy not found",
                "scipy is required for MATLAB export.\nInstall with: pip install scipy",
            )
            return

        filename = self._ask_save_path(
            "Save Bins",
            self.loaded_mat_path or "AllData_And_Bins.mat",
            "MATLAB Files (*.mat);;All Files (*)",
            ".mat",
        )
        if not filename:
            return

        csv_filename = os.path.join(os.path.dirname(filename), "bins.csv")

        overlaps = self._find_overlapping_bin_pairs()
        if overlaps:
            reply = QtWidgets.QMessageBox.question(
                None,
                "Overlapping Bins Detected",
                f"{len(overlaps)} overlapping bin pair(s) were detected.\n\n"
                "Do you want to save anyway?",
                QtWidgets.QMessageBox.StandardButton.Yes |
                QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply != QtWidgets.QMessageBox.StandardButton.Yes:
                return

        # Busy indicator, since the .mat file can be large.
        progress = QtWidgets.QProgressDialog("Saving bins…", None, 0, 0)
        progress.setWindowTitle("Please wait")
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.show()
        QtWidgets.QApplication.processEvents()

        try:
            # The CSV is written first so the user has it even if the .mat write fails.
            progress.setLabelText("Writing CSV file…")
            QtWidgets.QApplication.processEvents()

            with open(csv_filename, "w", newline="") as f:
                writer = csv.writer(f)
                for start, stop in self.bins:
                    writer.writerow([start, stop])

            progress.setLabelText("Writing MATLAB file…")
            QtWidgets.QApplication.processEvents()

            # Base variables: the existing file wins when it exists, so
            # overwriting keeps everything else in it. For a new file, fall
            # back to the loaded dataset's variables.
            payload = {}
            if os.path.isfile(filename):
                payload = loadmat(filename, squeeze_me=False)
                payload = {k: v for k, v in payload.items() if not k.startswith('__')}
            elif isinstance(self.loaded_mat_payload, dict):
                payload = dict(self.loaded_mat_payload)

            if 'bins' in payload:
                payload['bins_old'] = payload.pop('bins')
            payload['bins'] = self._bins_as_matlab_array()
            savemat(filename, payload, long_field_names=True, do_compression=True)

            self.loaded_mat_path = filename

            progress.close()
            self.unsaved_changes = False
            QtWidgets.QMessageBox.information(
                None, "Save successful",
                f"Bins saved to:<br>{escape(filename)}<br>{escape(csv_filename)}"
                f"<br><br>{CITATION_HTML}",
            )
        except Exception as exc:
            progress.close()
            QtWidgets.QMessageBox.critical(
                None, "Save failed", f"Could not save bins: {exc}"
            )
