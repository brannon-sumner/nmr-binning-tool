# NMR Binning Tool

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25019443.svg)](https://doi.org/10.5281/zenodo.25019443)
[![Latest Release](https://img.shields.io/github/v/release/brannon-sumner/nmr-binning-tool)](https://github.com/brannon-sumner/nmr-binning-tool/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/brannon-sumner/nmr-binning-tool/total)](https://github.com/brannon-sumner/nmr-binning-tool/releases)
[![License](https://img.shields.io/github/license/brannon-sumner/nmr-binning-tool)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python)](https://www.python.org/)
[![uv](https://img.shields.io/badge/Package%20Manager-uv-purple)](https://docs.astral.sh/uv/)

An interactive, Python-based graphical tool for defining, visualizing, and editing nuclear magnetic resonance (NMR) spectral bins. The tool is designed to support metabolomics workflows by enabling researchers to inspect spectral regions, refine bin boundaries, and export bin definitions for downstream quantitative and statistical analyses.

## Features

- High performance interactive visualization of multiple NMR spectra.
- Manual creation, adjustment, and removal of spectral bins.
- Independent bin boundaries, allowing unwanted spectral regions to be excluded.
- Interactive zooming and panning for detailed inspection of spectral regions.
- Export of bin boundaries to CSV and MATLAB-compatible (`.mat`) files for downstream processing.

  <img width="1919" height="1028" alt="Bins Panels - Study Name Censored" src="assets/Bins Panels - Study Name Censored.png" />
  <img width="1919" height="1028" alt="Back to Baseline Shoulders" src="assets/Back to Baseline Shoulders.png" />


## Installation

The NMR Binning Tool can be run as a standalone Windows executable,
directly from GitHub using `uvx`, or from a local copy of the source code.

### Option 1 — Standalone Windows executable (recommended)

Download the latest Windows executable from the
[GitHub Releases](https://github.com/brannon-sumner/nmr-binning-tool/releases/latest) page.

[![Download Windows](https://img.shields.io/badge/Download-Windows-blue?logo=windows)](https://github.com/brannon-sumner/nmr-binning-tool/releases/latest/download/NMR-Binning-Tool-Windows-x64.exe)

Once downloaded, launch the executable. No installation of Python,
uv, or additional Python packages is required.

### Option 2 — Run directly from GitHub using uvx

The application can be downloaded and launched directly from GitHub
using [uv](https://docs.astral.sh/uv/).

#### Install uv

**Windows (PowerShell):**

```powershell
winget install --id astral-sh.uv -e
```

**macOS or Linux (terminal):**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

For alternative installation methods, see the
[official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/).

Restart your terminal if necessary and verify the installation:

```bash
uv --version
```

#### Launch the application

```bash
uvx --from git+https://github.com/brannon-sumner/nmr-binning-tool.git nmr-binning-tool
```

uv will automatically obtain the application, create an isolated
Python environment, install the required dependencies, and launch
the application.

The same command can be used to launch the application subsequently.

### Option 3 — Install from source

This method is recommended for developers and researchers who wish
to reproduce the dependency environment or modify the source code.

Install uv and [Git](https://git-scm.com/downloads) if they are not
already available.

Clone the repository:

```bash
git clone https://github.com/brannon-sumner/nmr-binning-tool.git
cd nmr-binning-tool
```

Alternatively, select **Code → Download ZIP** on the GitHub repository
page, extract the archive, and open a terminal in the extracted folder.

Install the required dependencies:

```bash
uv sync --locked --no-dev
```

Launch the application:

```bash
uv run --locked --no-dev nmr-binning-tool
```

The virtual environment does not need to be activated manually.
The application can be launched using the same command on
subsequent occasions.

### Platform compatibility

The standalone executable is intended for 64-bit Windows systems.
The Python-based installation may also support macOS and Linux,
subject to platform compatibility.

The application can be launched using this command on subsequent occasions. The virtual environment does not need to be activated manually.

## Usage

1. Launch the application using the command above.
2. Load the NMR spectral data using the application's interface.
3. Inspect the spectra and navigate to regions of interest.
4. Create or adjust bin boundaries to capture the desired spectral regions.
5. Export the bin definitions for downstream processing.

When using the tool for research, retain the original spectra, exported bin boundaries, preprocessing parameters, and software version to support reproducibility. Bin definitions should be reviewed for suitability before quantitative analysis.

## Updating the software

### Standalone Windows executable

Download the latest executable from the
[GitHub Releases](https://github.com/brannon-sumner/nmr-binning-tool/releases/latest)
page and replace the previous executable.

### uvx installation

To check for updates and launch the application, run:

```bash
uvx --refresh --from git+https://github.com/brannon-sumner/nmr-binning-tool.git nmr-binning-tool
```

### Source installation

If the repository was downloaded using Git, run the following
commands from the project folder:

```bash
git pull
uv sync --locked --no-dev
uv run --locked --no-dev nmr-binning-tool
```

### Scientific reproducibility

For reproducible research, use a specific tagged release or commit
and record its identifier rather than relying on the latest
development version.

A specific release can be launched using uvx. For example:

```bash
uvx --from git+https://github.com/brannon-sumner/nmr-binning-tool.git@v1.2.1 nmr-binning-tool
```

For dependency-level reproducibility, use the source installation
method with the corresponding release's uv.lock file.

For reproducible research, use a specific tagged release or commit and record its identifier rather than relying on the latest development version.

## Citation

If you use the NMR Binning Tool to define, modify, or export NMR spectral bins as part of your research, please cite the specific version of the software used in your publication, thesis, or other scholarly work.

Citation metadata is also provided in [`CITATION.cff`](CITATION.cff) and can be accessed through the **Cite this repository** option on GitHub.
The application's **Citation** button and save confirmation also show the citation and a link to its DOI.

**Suggested citation format:**

> Sumner, B. (2026). NMR Binning Tool (Version v1.2.1) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25019443

A version-specific DOI, if available, is preferred for formal academic citations. This is avaliable through Zenodo.

## Reporting issues and contributing

Bug reports, feature requests, and contributions are welcome through the GitHub Issues and Pull Requests interfaces. When reporting an issue, include the software version, operating system, and steps required to reproduce the problem. Please do not upload confidential, identifiable, or restricted research data.

## License

This project is distributed under the [MIT License](LICENSE).

## Author

**Brannon Sumner**  
Department of Neuroscience, University of Lethbridge, Canada
