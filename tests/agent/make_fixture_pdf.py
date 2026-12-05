"""Builds the synthetic report used by the agent tests (no real company data)."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["pdf.fonttype"] = 42
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

PAGES = [
    ["Example Industries AG", "Sustainability Report 2025"],
    ["Contents", "Strategy 3", "Climate 4"],
    ["Strategy", "Group revenue 2025: EUR 12,500 million", "Employees: 41,000"],
    ["GHG emissions (t CO2e)                2025        2024",
     "Scope 1                           1,234,000   1,300,000",
     "Scope 2 (location-based)            456,000     470,000",
     "Scope 2 (market-based)              210,000     250,000",
     "Scope 3 total                     9,870,000  10,100,000",
     "Cat. 1 Purchased goods            6,100,000   6,300,000",
     "Cat. 11 Use of sold products      3,770,000   3,800,000",
     "2024 values restated after an acquisition."],
    ["Targets", "Reduce scope 1 and 2 emissions by 42 % by 2030 from 2019 (SBTi validated).",
     "Renewable electricity share: 78 %"],
]


def build(path: Path) -> Path:
    with PdfPages(path) as pp:
        for lines in PAGES:
            fig = plt.figure(figsize=(8.27, 11.69))
            for i, line in enumerate(lines):
                fig.text(0.08, 0.9 - 0.04 * i, line, family="monospace", fontsize=10)
            pp.savefig(fig)
            plt.close(fig)
    return path


if __name__ == "__main__":
    build(Path(__file__).parent / "fixtures" / "report_2025.pdf")
