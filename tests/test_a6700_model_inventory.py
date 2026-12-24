"""Plan S: the ILCE-6700 hardware model inventory (docs/a6700-cp/INVENTORY.md and models/).

The index holds one compact row per block; each row links one Markdown file under
docs/a6700-cp/models/ that carries the text (identity, status and options, sources, function
coverage, code, open items, records). Checked here:

- every index row links an existing model file and every model file is linked from the index;
- front lines (Status, Audit) and the required headings are present; Status and Audit equal the
  index row;
- Modelled values are in the enum; a file that is not audited has no Function coverage rows;
  Audit = complete needs non-empty Sources audited and no "not audited" row;
- section 6 counts equal a recount of the index rows;
- every E-id in models/ resolves to a docs/evidence record (only tokens E<digits>);
- option names in the Options lines exist in the emulators checkout's a6700_options.json
  (skipped when that checkout is absent).

Hermetic otherwise: no QEMU, no network, no Ghidra.
"""
import json
import re
import unittest
from pathlib import Path

from project_paths import emulator_dir

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "a6700-cp"
INDEX = DOC / "INVENTORY.md"
MODELS = DOC / "models"
EVIDENCE = ROOT / "docs" / "evidence"

STATUS_ENUM = ("model", "stand-in", "opt-in", "stub", "missing")
AUDIT_ENUM = ("not audited", "partial", "complete")
MODELLED_ENUM = ("yes", "partial", "no", "[U]")
HEADINGS = ("## Identity", "## Status and options", "## Sources audited", "## Function coverage",
            "## Code", "## Open", "## Records")
FUNCTION_HEADER = ["Function", "Evidence", "Used by", "Modelled", "Label"]
INDEX_HEADER = "| # | Block | Status | Audit | Model file |"
COUNT_GROUPS = (("AP", r"A\d+"), ("CP", r"C\d+"), ("Adam", r"AD\d+"), ("Aux", r"X\d+"),
                ("Memory", r"M\d+"), ("Shared links", r"L\d+"))

INDEX_ROW = re.compile(r"^\| ([A-Z]+\d+) \| [^|]* \| ([^|]+?) \| ([^|]+?) \| \[([A-Z]+\d+)\]\((models/[^)]+)\) \|$")
E_ID = re.compile(r"\bE(\d+)\b")
BACKTICK = re.compile(r"`([^`]+)`")
PARENS = re.compile(r"\([^()]*\)")
OPTION_NAME = re.compile(r"[a-z][a-z0-9-]*")


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def _section(lines, heading):
    """Lines under ``heading`` up to the next ``## `` heading (None if the heading is absent)."""
    if heading not in lines:
        return None
    start = lines.index(heading) + 1
    out = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        out.append(line)
    return out


def _table(lines):
    """(header, rows) of the first pipe table in ``lines``; rows are cell lists, separators skipped."""
    header, rows = None, []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set(cells[0]) <= set("-"):
            continue
        rows.append(cells)
    return header, rows


def _index_rows():
    rows = {}
    for line in _lines(INDEX):
        m = INDEX_ROW.match(line)
        if m:
            rows[m.group(1)] = {"status": m.group(2), "audit": m.group(3), "link": m.group(5)}
    return rows


def _manifest_names():
    """Option names of every machine in a6700_options.json, or None when the checkout is absent."""
    try:
        path = emulator_dir("qemu-a6700") / "a6700_options.json"
    except Exception:
        return None
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    names = set()
    for options in data.get("machines", {}).values():
        names.update(options)
    return names


class ModelInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_text = INDEX.read_text(encoding="utf-8")
        cls.index_lines = cls.index_text.splitlines()
        cls.rows = _index_rows()
        cls.model_files = sorted(MODELS.glob("*.md"))
        cls.models = {p.name: _lines(p) for p in cls.model_files}

    def test_index_header_has_no_open_column(self):
        self.assertIn(INDEX_HEADER, self.index_lines)
        self.assertNotIn("| # | Block | Status | Audit | Model file | Open |", self.index_lines)

    def test_every_index_row_links_an_existing_model_file(self):
        self.assertTrue(self.rows, "no index rows parsed from INVENTORY.md")
        for rid, row in self.rows.items():
            with self.subTest(row=rid):
                self.assertTrue((DOC / row["link"]).is_file(), row["link"])

    def test_every_model_file_is_linked_from_the_index_once(self):
        linked = [row["link"] for row in self.rows.values()]
        self.assertEqual(len(linked), len(set(linked)), "a model file is linked from two index rows")
        on_disk = {f"models/{p.name}" for p in self.model_files}
        self.assertEqual(set(linked), on_disk)

    def test_front_line_and_headings_present(self):
        for name, lines in self.models.items():
            with self.subTest(file=name):
                front = lines[:12]
                self.assertTrue(any(re.fullmatch(r"Status: \S+", x) for x in front), "Status front line")
                self.assertTrue(any(re.fullmatch(r"Audit: .+", x) for x in front), "Audit front line")
                for heading in HEADINGS:
                    self.assertIn(heading, lines)

    def test_status_and_audit_equal_the_index_row(self):
        by_link = {row["link"]: (rid, row) for rid, row in self.rows.items()}
        for name, lines in self.models.items():
            with self.subTest(file=name):
                self.assertIn(f"models/{name}", by_link)
                _, row = by_link[f"models/{name}"]
                status = next(x for x in lines if x.startswith("Status: ")).split(": ", 1)[1]
                audit = next(x for x in lines if x.startswith("Audit: ")).split(": ", 1)[1]
                self.assertEqual(status, row["status"])
                self.assertEqual(audit, row["audit"])
                self.assertIn(row["status"], STATUS_ENUM)
                self.assertIn(row["audit"], AUDIT_ENUM)

    def test_function_coverage_enum_and_audit_rules(self):
        for name, lines in self.models.items():
            with self.subTest(file=name):
                section = _section(lines, "## Function coverage")
                header, rows = _table(section)
                self.assertEqual(header, FUNCTION_HEADER)
                audit = next(x for x in lines if x.startswith("Audit: ")).split(": ", 1)[1]
                for cells in rows:
                    self.assertEqual(len(cells), 5, cells)
                    self.assertIn(cells[3], MODELLED_ENUM, cells)
                if audit == "not audited":
                    self.assertEqual(rows, [], "a not audited file has an empty Function coverage table")
                if audit == "complete":
                    sources = [x for x in _section(lines, "## Sources audited") if x.startswith("- ")]
                    self.assertTrue(sources, "complete needs non-empty Sources audited")
                    self.assertTrue(all(cells[3] != "not audited" for cells in rows))

    def test_section_six_counts_equal_a_recount(self):
        table_lines = _section(self.index_lines, "## 6. Counts (2026-12-15, the first bold status word of each row; "
                                                  "the test recounts them from the table above)")
        if table_lines is None:
            table_lines = next(
                (self.index_lines[i + 1:] for i, x in enumerate(self.index_lines) if x.startswith("## 6. Counts")),
                None)
        self.assertIsNotNone(table_lines, "section 6 is missing")
        header, rows = _table(table_lines)
        self.assertEqual(header, ["Side", "model", "stand-in", "opt-in", "stub", "missing", "rows"])
        by_label = {cells[0].split(" (")[0]: cells for cells in rows}
        covered = set()
        for label, pattern in COUNT_GROUPS:
            members = [rid for rid in self.rows if re.fullmatch(pattern, rid)]
            covered.update(members)
            counts = [sum(1 for rid in members if self.rows[rid]["status"] == s) for s in STATUS_ENUM]
            with self.subTest(group=label):
                self.assertIn(label, by_label)
                self.assertEqual([int(x) for x in by_label[label][1:6]], counts)
                self.assertEqual(int(by_label[label][6]), len(members))
        self.assertEqual(covered, set(self.rows), "an index row is in no count group")

    def test_every_e_id_in_models_resolves_to_an_evidence_record(self):
        missing = {}
        for name, lines in self.models.items():
            for token in sorted(set(E_ID.findall("\n".join(lines)))):
                if not list(EVIDENCE.glob(f"{token}-*.md")):
                    missing.setdefault(name, []).append(f"E{token}")
        self.assertEqual(missing, {})

    def test_status_and_options_names_exist_in_the_options_manifest(self):
        names = _manifest_names()
        if names is None:
            self.skipTest("emulators checkout (a6700_options.json) absent")
        unknown = {}
        for name, lines in self.models.items():
            section = _section(lines, "## Status and options") or []
            for line in section:
                if not line.startswith("- Options"):
                    continue
                body = PARENS.sub("", line)
                for token in BACKTICK.findall(body):
                    if "*" in token:
                        continue
                    base = token.split("=", 1)[0]
                    if OPTION_NAME.fullmatch(base) and base not in names:
                        unknown.setdefault(name, []).append(base)
        self.assertEqual(unknown, {})


if __name__ == "__main__":
    unittest.main()
