"""Assemble the Project-2 report into one Word file in the KASIT handbook format.

    python docs/project2_report/build_report.py [--out docs/project2_report/Project2_Report.docx]

Needs pandoc and python-docx. Sections that do not exist yet are listed as missing (not an error).

What the handbook asks for and where it is done here (KASIT Graduation Project Handbook):
  2.3-2.7  Times New Roman 12 pt (10 pt captions / tables); line spacing 2.0 (single in tables);
           chapter headings centred, bold, capitals, 14 pt; sub-headings left, 12 pt; 4 pt between
           paragraphs; first line indented 1.25 cm; no heading alone at the bottom of a page
  3.1      margins left 3 cm, top / right / bottom 2 cm (cover and title page: top / bottom 6 cm)
  3.2      title page = i (not printed); preliminary pages ii, iii, ...; main text 1, 2, 3 ...;
           page number centred at the bottom, 1.3 cm from the edge
  3.3      fully justified
  3.4      figure caption below the figure, table caption above the table
  4.1-4.6  order: cover, title page, abstract, acknowledgements, contents, list of tables, list of
           figures, list of abbreviations, chapters, references; contents and lists are Word fields
           (Word fills in the page numbers when the file is opened: answer "Yes" to update fields)
"""
import argparse
import copy
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ORDER = ["front_matter.md", "ch1_introduction.md",
         "ch2_1_datasets.md", "ch2_2_communication.md", "ch2_3_noise_channel.md", "ch2_4_comparison.md",
         "ch3_1_overview.md", "ch3_2_data.md", "ch3_3_protocol.md", "ch3_4_traffic_insertion_labels.md",
         "ch3_5_a0.md", "ch3_5_a1.md", "ch3_5_a2.md", "ch3_5_a3.md", "ch3_5_a4.md", "ch3_5_a5.md", "ch3_5_a6.md",
         "ch3_6_b1_b2.md", "ch3_6_b3_b4_b5.md", "ch3_6_b6.md", "ch3_6_b8_presets.md",
         "ch3_7_validation.md", "ch4_system_design.md", "ch5_implementation_m3.md", "ch6_results_m3.md",
         "ch7_conclusions.md", "references.md"]

# A section whose file does not exist yet appears as its heading only (left empty for its writer).
# The writer's file must start with the same heading(s).
STUBS = {
    "ch2_1_datasets.md": "# CHAPTER TWO: PROJECT BACKGROUND AND LITERATURE REVIEW\n\n## 2.1 RF Drone Detection and Datasets",
    "ch2_2_communication.md": "## 2.2 Drone and Swarm Communication",
    "ch2_3_noise_channel.md": "## 2.3 Receiver Noise, Channel Models and Validation of Synthetic RF Data",
    "ch2_4_comparison.md": "## 2.4 Comparison of Related Work and the Research Gap",
    "ch3_2_data.md": "## 3.2 Dataset Collection and Pre-processing",
    "ch3_3_protocol.md": "## 3.3 Message Protocol and Modulation",
    "ch3_5_a0.md": "## 3.5 Phase A: A Realistic Base\n\n### 3.5.1 Measurements of the Recordings (A0)",
    "ch3_5_a1.md": "### 3.5.2 One-Real Background (A1)",
    "ch3_5_a3.md": "### 3.5.4 Frequency Shift (A3)",
    "ch3_5_a4.md": "### 3.5.5 Receiver Imperfections (A4)",
    "ch3_5_a6.md": "### 3.5.7 12-bit Rounding and Re-snap (A6)",
    "ch3_6_b3_b4_b5.md": "### 3.6.3 Fading (B3)\n\n### 3.6.4 Echoes (B4)\n\n### 3.6.5 Extra Background Noise (B5)",
    "ch3_6_b6.md": "### 3.6.6 Wi-Fi and Bluetooth Backgrounds (B6)",
    "ch3_7_validation.md": "## 3.7 The Validation Protocol",
    "ch4_system_design.md": "# CHAPTER FOUR: SYSTEM DESIGN",
    "ch7_conclusions.md": "# CHAPTER SEVEN: CONCLUSIONS AND FUTURE RESEARCH WORK",
}

# Cover and title page (handbook 4.2, 4.3). Values in [brackets] are still to be filled in.
TITLE = "A Validated Simulated RF Dataset of Drone-Swarm Communication Built from Real Single-Drone Recordings"
STUDENTS = [("Mohammad Maali", "[Reg. No.]"), ("Mohammad Ghabboun", "[Reg. No.]"),
            ("Abdelhamid Ghannam", "[Reg. No.]"), ("Ahmad Milhem", "[Reg. No.]")]
SUPERVISOR = "[Name of Supervisor]"
DEPARTMENT = "[NAME OF DEPARTMENT]"
MONTH_YEAR = "[MONTH YEAR]"

FRONT_HEADINGS = ("ABSTRACT", "ACKNOWLEDGEMENTS", "LIST OF ABBREVIATIONS")


# --- styles ---------------------------------------------------------------------------------------
def reference_docx(path):
    """pandoc's default reference.docx with the handbook's styles."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    data = subprocess.run(["pandoc", "--print-default-data-file", "reference.docx"],
                          capture_output=True, check=True).stdout
    with open(path, "wb") as f:
        f.write(data)
    d = docx.Document(path)
    for st in d.styles:
        try:
            st.font.name = "Times New Roman"
            st.font.color.rgb = None
        except (AttributeError, ValueError):
            pass
    for name in ("Normal", "Body Text", "First Paragraph"):
        if name in [s.name for s in d.styles]:
            pf = d.styles[name].paragraph_format
            d.styles[name].font.size = Pt(12)
            pf.line_spacing = 2.0
            pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pf.space_before, pf.space_after = Pt(0), Pt(4)
            pf.widow_control = True
    for st in d.styles:                     # tables and tight lists: single spacing, 10 pt (2.3, 2.5)
        if st.name == "Compact":
            st.font.size = Pt(10)
            st.paragraph_format.line_spacing = 1.0
            st.paragraph_format.space_after = Pt(2)
    for name, size, centre in (("Heading 1", 14, True), ("Heading 2", 12, False), ("Heading 3", 12, False)):
        s = d.styles[name]
        s.font.size, s.font.bold, s.font.italic = Pt(size), True, False
        pf = s.paragraph_format
        pf.alignment = WD_ALIGN_PARAGRAPH.CENTER if centre else WD_ALIGN_PARAGRAPH.LEFT
        pf.keep_with_next = True             # never a heading alone at the bottom of a page (2.7)
        pf.space_before, pf.space_after = Pt(12 if centre else 8), Pt(6)
        pf.line_spacing = 1.5
        if centre:
            s.font.all_caps = True
            pf.page_break_before = True      # every chapter (and front-matter part) on a new page
    for st in d.styles:
        if st.name in ("Caption", "Image Caption", "Table Caption"):
            st.font.size, st.font.italic = Pt(10), False
            st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
            st.paragraph_format.line_spacing = 1.0
            st.paragraph_format.space_after = Pt(8)
        if st.name == "Table Caption":
            st.paragraph_format.keep_with_next = True     # caption above, on the table's page
    d.save(path)


# --- low-level helpers ----------------------------------------------------------------------------
def _qn(tag):
    from docx.oxml.ns import qn
    return qn(tag)


def _field_runs(paragraph, instr, placeholder="Right-click and choose Update Field."):
    """A Word field (TOC, PAGE, ...) inside `paragraph`."""
    from docx.oxml import OxmlElement

    def run_with(child):
        r = OxmlElement("w:r")
        r.append(child)
        paragraph._p.append(r)
        return r
    fc = OxmlElement("w:fldChar"); fc.set(_qn("w:fldCharType"), "begin"); fc.set(_qn("w:dirty"), "true")
    run_with(fc)
    it = OxmlElement("w:instrText"); it.set(_qn("xml:space"), "preserve"); it.text = f" {instr} "
    run_with(it)
    fs = OxmlElement("w:fldChar"); fs.set(_qn("w:fldCharType"), "separate")
    run_with(fs)
    t = OxmlElement("w:t"); t.text = placeholder
    run_with(t)
    fe = OxmlElement("w:fldChar"); fe.set(_qn("w:fldCharType"), "end")
    run_with(fe)


def _set_section(sect_pr, top_cm, bottom_cm, page_fmt=None, start=None, title_page=False):
    """Margins (handbook 3.1) and page numbering (3.2) of one section (a w:sectPr element)."""
    from docx.oxml import OxmlElement
    from docx.shared import Cm
    for tag in ("w:pgMar", "w:pgNumType", "w:titlePg"):
        for el in sect_pr.findall(_qn(tag)):
            sect_pr.remove(el)
    mar = OxmlElement("w:pgMar")
    for k, v in (("top", top_cm), ("right", 2), ("bottom", bottom_cm), ("left", 3),
                 ("header", 1.25), ("footer", 1.3), ("gutter", 0)):
        mar.set(_qn(f"w:{k}"), str(int(Cm(v).twips)))
    sect_pr.append(mar)
    if page_fmt:
        pg = OxmlElement("w:pgNumType")
        pg.set(_qn("w:fmt"), page_fmt)
        if start is not None:
            pg.set(_qn("w:start"), str(start))
        sect_pr.append(pg)
    if title_page:
        sect_pr.append(OxmlElement("w:titlePg"))


def _section_break_after(paragraph, body_sect_pr):
    """End a section after `paragraph` (a new page); returns the new section's w:sectPr."""
    from docx.oxml import OxmlElement
    sp = copy.deepcopy(body_sect_pr)
    for tag in ("w:headerReference", "w:footerReference"):
        for el in sp.findall(_qn(tag)):
            sp.remove(el)
    t = sp.find(_qn("w:type"))
    if t is None:
        t = OxmlElement("w:type")
        sp.insert(0, t)
    t.set(_qn("w:val"), "nextPage")
    ppr = paragraph._p.get_or_add_pPr()
    ppr.append(sp)
    return sp


def _new_paragraph_before(anchor, text="", size=None, bold=False, centre=True, caps=False, style=None,
                          space_after=None, line=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    p = anchor.insert_paragraph_before("", style=style)
    if text:
        r = p.add_run(text)
        r.font.name = "Times New Roman"
        r.bold = bold
        r.font.all_caps = caps
        if size:
            r.font.size = Pt(size)
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.CENTER if centre else WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.first_line_indent = 0
    if space_after is not None:
        pf.space_after = Pt(space_after)
    if line is not None:
        pf.line_spacing = line
    return p


def _footer_page_number(section):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    section.footer.is_linked_to_previous = False
    p = section.footer.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _field_runs(p, "PAGE", placeholder="1")


# --- the handbook layout ----------------------------------------------------------------------------
def handbook_layout(path):
    import docx
    from docx.shared import Cm, Pt
    d = docx.Document(path)
    paras = d.paragraphs
    body_sect_pr = d.sections[-1]._sectPr

    # 1. "Table 3.4: ..." lines become table captions (above the table, 3.4; listed in LIST OF TABLES);
    #    first-line indent 1.25 cm for normal text paragraphs (not lists, equations, captions)
    import re
    style_names = [st.name for st in d.styles]
    for p in paras:
        if re.match(r"^Table \d+\.\d+:", p.text.strip()) and "Table Caption" in style_names:
            p.style = d.styles["Table Caption"]
    for p in paras:
        if p.style.name in ("Body Text", "First Paragraph") and p._p.pPr is not None \
                and p._p.pPr.find(_qn("w:numPr")) is not None:
            continue
        if p.style.name in ("Body Text", "First Paragraph"):
            if p._p.find(".//" + _qn("m:oMathPara")) is not None:
                continue
            p.paragraph_format.first_line_indent = Cm(1.25)

    headings = [p for p in paras if p.style.name == "Heading 1"]
    first_front = next((p for p in headings if p.text.strip().upper() in FRONT_HEADINGS), None)
    first_chapter = next((p for p in headings if p.text.strip().upper() not in FRONT_HEADINGS), None)
    if first_front is None or first_chapter is None:
        d.save(path)
        return

    # 2. cover page (4.2) and title page (4.3), before the abstract
    pf = first_front.paragraph_format
    names = [f"{n}   {r}" for n, r in STUDENTS]
    for txt, size, bold in ([(TITLE.upper(), 18, True), ("", None, False)]
                            + [(n, 14, False) for n in names] + [("", None, False), ("[UJ LOGO]", 14, False),
                                                                 ("", None, False), (DEPARTMENT, 14, False),
                                                                 ("KING ABDULLAH II SCHOOL OF INFORMATION TECHNOLOGY", 14, False),
                                                                 ("THE UNIVERSITY OF JORDAN", 14, False),
                                                                 (MONTH_YEAR, 14, False)]):
        last_cover = _new_paragraph_before(first_front, txt, size, bold, line=1.5)
    cover_sp = _section_break_after(last_cover, body_sect_pr)
    _set_section(cover_sp, 6, 6)                       # cover: no page number
    for txt, size, bold in ([(TITLE.upper(), 18, True), ("", None, False)]
                            + [(n, 14, False) for n in names]
                            + [("", None, False), (f"Project Supervisor: {SUPERVISOR}", 14, False),
                               ("", None, False), ("[UJ LOGO]", 14, False)]):
        last_title = _new_paragraph_before(first_front, txt, size, bold, line=1.5)
    title_sp = _section_break_after(last_title, body_sect_pr)
    _set_section(title_sp, 6, 6, page_fmt="lowerRoman", start=1)   # title page = i, not printed
    first_front.paragraph_format.page_break_before = False         # the section break makes the new page

    # 3. contents, list of tables, list of figures: before the list of abbreviations (4.1)
    abbrev = next(p for p in headings if p.text.strip().upper() == "LIST OF ABBREVIATIONS")
    for title, instr in (("TABLE OF CONTENTS", 'TOC \\o "1-3" \\h \\z \\u'),
                         ("LIST OF TABLES", 'TOC \\h \\z \\t "Table Caption,1"'),
                         ("LIST OF FIGURES", 'TOC \\h \\z \\t "Image Caption,1"')):
        h = _new_paragraph_before(abbrev, title, 14, True, space_after=12)
        h.paragraph_format.page_break_before = True
        h.paragraph_format.keep_with_next = True
        f = _new_paragraph_before(abbrev, centre=False, line=1.5)
        _field_runs(f, instr)

    # 4. end of the front matter: section break before chapter 1
    last_front = first_chapter.insert_paragraph_before("")
    first_chapter.paragraph_format.page_break_before = False     # the section break makes the new page
    front_sp = _section_break_after(last_front, body_sect_pr)
    _set_section(front_sp, 2, 2, page_fmt="lowerRoman")           # ii, iii, ... (continues from i)
    _set_section(body_sect_pr, 2, 2, page_fmt="decimal", start=1)

    # 5. footers: page number centred (none on the cover or on the title page = i)
    d.save(path)
    d = docx.Document(path)
    secs = d.sections                   # cover, title page, front matter, main text
    for s in secs[:2]:
        s.footer.is_linked_to_previous = False
        for p in s.footer.paragraphs:
            p.text = ""
    for s in secs[2:]:
        _footer_page_number(s)

    # 6. ask Word to fill in the contents and lists when the file is opened
    from docx.oxml import OxmlElement
    settings = d.settings.element
    if settings.find(_qn("w:updateFields")) is None:
        u = OxmlElement("w:updateFields")
        u.set(_qn("w:val"), "true")
        settings.append(u)
    d.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "Project2_Report.docx"))
    a = ap.parse_args(argv)
    present = [f for f in ORDER if os.path.isfile(os.path.join(HERE, f))]
    missing = [f for f in ORDER if f not in present]
    with tempfile.TemporaryDirectory() as tmp:
        ref = os.path.join(tmp, "reference.docx")
        reference_docx(ref)
        files = []
        for f in ORDER:
            if f in present:
                files.append(os.path.join(HERE, f))
            elif f in STUBS:
                stub = os.path.join(tmp, f)
                with open(stub, "w", encoding="utf-8") as fh:
                    fh.write(STUBS[f] + "\n")
                files.append(stub)
        cmd = ["pandoc", *files, "-o", os.path.abspath(a.out), "--reference-doc", ref,
               "--resource-path", HERE, "-f", "markdown"]
        subprocess.run(cmd, cwd=HERE, check=True)
    handbook_layout(os.path.abspath(a.out))
    print(f"written {a.out} from {len(present)} section file(s)")
    if missing:
        print("empty (heading only, not written yet):", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
