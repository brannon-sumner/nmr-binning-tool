# NMR Binning Tool

An interactive, Python-based graphical tool for defining, visualizing, and editing nuclear magnetic resonance (NMR) spectral bins. The tool is designed to support metabolomics workflows by enabling researchers to inspect spectral regions, refine bin boundaries, and export bin definitions for downstream quantitative and statistical analyses.

## Features

- Interactive visualization of multiple NMR spectra.
- Manual creation, adjustment, and removal of spectral bins.
- Independent bin boundaries, allowing unwanted spectral regions to be excluded.
- Interactive zooming and panning for detailed inspection of spectral regions.
- Export of bin boundaries to CSV and MATLAB-compatible (`.mat`) files for downstream processing.

## Installation

The project uses [uv](https://docs.astral.sh/uv/) to manage Python versions, dependencies, and virtual environments. No manual installation of individual Python packages is required.

### 1. Install uv

**Windows (PowerShell):**

```powershell
winget install --id astral-sh.uv -e
```

**macOS or Linux (terminal):**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

For alternative installation methods, see the [official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/). Restart your terminal if necessary and verify the installation:

```bash
uv --version
```

### 2. Download the repository

Install [Git](https://git-scm.com/downloads) if it is not already available, then run:

```bash
git clone https://github.com/YOUR-USERNAME/nmr-binning-tool.git
cd nmr-binning-tool
```

Alternatively, select **Code → Download ZIP** on the GitHub repository page, extract the archive, and open a terminal in the extracted project folder.

### 3. Install dependencies

From the project folder, run:

```bash
uv sync --locked
```

uv will create an isolated virtual environment and install the required dependencies according to the project's `pyproject.toml` and `uv.lock` files. If a compatible Python installation is unavailable, uv can download one automatically.

### 4. Launch the application

```bash
uv run --locked -m nmr_binning_tool.main
```

The application can be launched using this command on subsequent occasions. The virtual environment does not need to be activated manually.

## Usage

1. Launch the application using the command above.
2. Load the NMR spectral data using the application's interface.
3. Inspect the spectra and navigate to regions of interest.
4. Create or adjust bin boundaries to capture the desired spectral regions.
5. Export the bin definitions for downstream processing.

When using the tool for research, retain the original spectra, exported bin boundaries, preprocessing parameters, and software version to support reproducibility. Bin definitions should be reviewed for suitability before quantitative analysis.

## Updating the software

If the repository was downloaded using Git, run the following commands from the project folder to retrieve and install updates:

```bash
git pull
uv sync --locked
```

For reproducible research, use a specific tagged release or commit and record its identifier rather than relying on the latest development version.

## Citation

If you use the NMR Binning Tool to define, modify, or export NMR spectral bins as part of your research, please cite the specific version of the software used in your publication, thesis, or other scholarly work.

Citation metadata is provided in [`CITATION.cff`](CITATION.cff) and can be accessed through the **Cite this repository** option on GitHub.

**Suggested citation format:**

> Sumner, B. (Year of release). *NMR Binning Tool* (Version X.Y.Z) [Computer software]. GitHub. Repository URL or release DOI.

A version-specific DOI, if available, is preferred for formal academic citations.

## Reporting issues and contributing

Bug reports, feature requests, and contributions are welcome through the GitHub Issues and Pull Requests interfaces. When reporting an issue, include the software version, operating system, and steps required to reproduce the problem. Please do not upload confidential, identifiable, or restricted research data.

## License

This project is distributed under the [MIT License](LICENSE).

## Author

**Brannon Sumner**  
Department of Neuroscience, University of Lethbridge, Canada
