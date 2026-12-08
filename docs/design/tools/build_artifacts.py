"""Build the Word guide and matching SVG/draw.io diagrams.

Dependencies: python-docx and Node.js with sharp. Set NODE_BINARY and
NODE_PATH when using a managed runtime. Generated diagram files are overwritten.
"""

import html
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.opc.constants import RELATIONSHIP_TYPE as RT


ROOT = Path(__file__).resolve().parents[1]
DIAGRAMS = ROOT / "diagrams"
FONT = "Calibri"


class Diagram:
    """One geometry model generates both SVG artwork and editable mxGraph cells."""

    def __init__(self, name, width, height, title):
        self.name, self.width, self.height, self.title = name, width, height, title
        self.boxes = []
        self.edges = []

    def box(self, key, x, y, width, height, lines, fill="#EAF1F5", group=False):
        self.boxes.append(dict(key=key, x=x, y=y, width=width, height=height,
                               lines=lines, fill=fill, group=group))

    def edge(self, key, source, target, points, label="", lx=0, ly=0, dashed=False):
        self.edges.append(dict(key=key, source=source, target=target, points=points,
                               label=label, lx=lx, ly=ly, dashed=dashed))

    def save(self):
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" '
               f'height="{self.height}" viewBox="0 0 {self.width} {self.height}" '
               f'role="img" aria-labelledby="title">',
               f'<title id="title">{html.escape(self.title)}</title>',
               '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
               'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
               '<path d="M 0 0 L 10 5 L 0 10 z" fill="#365267"/></marker></defs>',
               '<rect width="100%" height="100%" fill="white"/>']
        mxfile = ET.Element("mxfile", host="app.diagrams.net", version="24.7.17")
        diagram = ET.SubElement(mxfile, "diagram", name=self.title, id=self.name)
        model = ET.SubElement(diagram, "mxGraphModel", dx=str(self.width), dy=str(self.height),
                              grid="1", gridSize="10", page="1", pageScale="1",
                              pageWidth=str(self.width), pageHeight=str(self.height))
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        for b in self.boxes:
            x, y, w, h = b["x"], b["y"], b["width"], b["height"]
            dash = ' stroke-dasharray="7 5"' if b["group"] else ""
            svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" '
                       f'fill="{b["fill"]}" stroke="#7290A3" stroke-width="2"{dash}/>')
            lines = b["lines"]
            start_y = y + 29 if b["group"] else y + h / 2 - (len(lines)-1)*14 + 8
            for i, line in enumerate(lines):
                svg.append(f'<text x="{x+w/2}" y="{start_y+i*28}" text-anchor="middle" '
                           f'font-family="Calibri, sans-serif" font-size="22" '
                           f'font-weight="{600 if i == 0 else 400}" fill="#182F40">'
                           f'{html.escape(line)}</text>')
            style = ("rounded=1;whiteSpace=wrap;html=0;" f'fillColor={b["fill"]};'
                     "strokeColor=#7290A3;fontColor=#182F40;fontSize=22;fontFamily=Calibri;")
            if b["group"]:
                style += "dashed=1;verticalAlign=top;spacingTop=8;"
            cell = ET.SubElement(root, "mxCell", id=b["key"], value="\n".join(lines),
                                 style=style, vertex="1", parent="1")
            ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w),
                          height=str(h), **{"as": "geometry"})
        for edge in self.edges:
            points = edge["points"]
            path = "M " + " L ".join(f"{x} {y}" for x, y in points)
            dash = ' stroke-dasharray="7 5"' if edge["dashed"] else ""
            svg.append(f'<path d="{path}" fill="none" stroke="#365267" stroke-width="2.5" '
                       f'marker-end="url(#arrow)"{dash}/>')
            style = ("edgeStyle=orthogonalEdgeStyle;rounded=0;html=0;endArrow=block;"
                     "strokeColor=#365267;strokeWidth=2;fontSize=20;")
            if edge["dashed"]:
                style += "dashed=1;"
            # Explicit endpoints preserve routing while source/target keep connectors editable.
            source_box = next(b for b in self.boxes if b["key"] == edge["source"])
            target_box = next(b for b in self.boxes if b["key"] == edge["target"])
            for prefix, point, box in [("exit", points[0], source_box),
                                       ("entry", points[-1], target_box)]:
                style += (f'{prefix}X={(point[0]-box["x"])/box["width"]};'
                          f'{prefix}Y={(point[1]-box["y"])/box["height"]};'
                          f'{prefix}Perimeter=0;')
            cell = ET.SubElement(root, "mxCell", id=edge["key"], style=style,
                                 edge="1", parent="1", source=edge["source"], target=edge["target"])
            geometry = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            if len(points) > 2:
                array = ET.SubElement(geometry, "Array", **{"as": "points"})
                for x, y in points[1:-1]:
                    ET.SubElement(array, "mxPoint", x=str(x), y=str(y))
            if edge["label"]:
                lx, ly = edge["lx"], edge["ly"]
                svg.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" '
                           'font-family="Calibri, sans-serif" font-size="20" '
                           f'fill="#365267">{html.escape(edge["label"])}</text>')
                label = ET.SubElement(root, "mxCell", id=edge["key"]+"-label",
                                      value=edge["label"], style="text;html=0;fontSize=20;fontColor=#365267;",
                                      vertex="1", parent="1")
                ET.SubElement(label, "mxGeometry", x=str(lx-145), y=str(ly-22),
                              width="290", height="30", **{"as": "geometry"})
        svg.append("</svg>")
        (DIAGRAMS / f"{self.name}.svg").write_text("\n".join(svg), encoding="utf-8")
        ET.indent(mxfile)
        ET.ElementTree(mxfile).write(DIAGRAMS / f"{self.name}.drawio", encoding="utf-8",
                                     xml_declaration=True)


def build_diagrams():
    DIAGRAMS.mkdir(exist_ok=True)
    d = Diagram("architecture", 1000, 575, "System context and inspection components")
    d.box("sender", 10, 20, 250, 100, ["Sending system", "Provider organization"])
    d.box("server", 375, 20, 250, 100, ["FHIR R4 server", "Document + index"])
    d.box("iqies", 740, 20, 250, 100, ["iQIES or operator", "Inspection caller"])
    d.box("sut", 10, 230, 980, 190, ["Inspector system under test"], "#F7F9FA", True)
    d.box("connector", 30, 300, 210, 85, ["Discover + fetch", "Source connector"])
    d.box("graph", 270, 300, 210, 85, ["Capture + resolve", "Evidence + identity"])
    d.box("validator", 510, 300, 210, 85, ["Validate + rules", "Explicit rule packs"])
    d.box("report", 750, 300, 210, 85, ["Report", "JSON and HTML"])
    d.box("deps", 370, 490, 340, 75, ["Local validator + terminology", "Locked IG packages"], "#F5F0E5")
    d.box("engine", 750, 490, 210, 75, ["Measure engine", "Future adapter"], "#F5F0E5")
    d.edge("submit", "sender", "server", [(260,70),(375,70)], "Submit", 317, 52)
    d.edge("read", "server", "connector", [(500,120),(500,190),(135,190),(135,300)], "Read selected input", 295, 178)
    d.edge("call", "iqies", "report", [(865,120),(865,300)], "API request", 775, 200)
    for index, (source, target, x1, x2) in enumerate([
        ("connector","graph",240,270), ("graph","validator",480,510), ("validator","report",720,750)
    ]):
        d.edge(f"flow{index}",source,target,[(x1,342),(x2,342)])
    d.edge("local", "deps", "validator", [(615,490),(615,385)])
    d.edge("future", "report", "engine", [(855,385),(855,490)], dashed=True)
    d.save()

    d = Diagram("workflow", 1000, 690, "Inspection workflow and failure handling")
    steps = [
        ("select", "1  Select latest candidate", "Scope, cutoff, receipt or proxy"),
        ("capture", "2  Capture document and index", "Version, attachment, exact bytes"),
        ("resolve", "3  Resolve graph and attribution", "Patient, providers, sender evidence"),
        ("validate", "4  Validate and evaluate", "Profiles, terminology, readiness"),
        ("publish", "5  Publish immutable report", "Findings, coverage, manifest"),
    ]
    for i, (key, heading, detail) in enumerate(steps):
        d.box(key, 25, 20+i*130, 565, 90, [heading,detail])
        if i:
            prev = steps[i-1][0]
            d.edge(f"step{i}",prev,key,[(307,20+(i-1)*130+90),(307,20+i*130)])
    d.box("stop", 690, 100, 285, 110, ["Selection or retrieval", "cannot complete", "Report explicit failure"], "#F8EBE5")
    d.box("partial", 690, 350, 285, 110, ["A check cannot finish", "Keep known findings", "Mark missing coverage"], "#F8EBE5")
    d.edge("selectfail","select","stop",[(590,65),(635,65),(635,125),(690,125)])
    d.edge("capturefail","capture","stop",[(590,195),(690,195)])
    d.edge("partialresult","validate","partial",[(590,455),(635,455),(635,405),(690,405)])
    d.edge("partialreport","partial","publish",[(830,460),(830,585),(590,585)])
    d.save()

    d = Diagram("outcomes", 1000, 450, "Independent result dimensions")
    d.box("evidence", 290, 10, 420, 80, ["Captured evidence + run manifest", "Inputs and versions remain explicit"])
    d.box("conformance", 10, 185, 305, 120, ["FHIR conformance", "Pass / fail / indeterminate", "Keep severity counts"])
    d.box("coverage", 347, 185, 305, 120, ["Execution coverage", "Complete / incomplete", "Failed / not run"])
    d.box("readiness", 685, 185, 305, 120, ["Measure data readiness", "Ready / not ready", "Indeterminate / not evaluated"])
    d.box("measure", 250, 365, 500, 70, ["Measure calculation is a separate result", "Not evaluated in the initial demonstration"], "#F5F0E5")
    for name, x in [("conformance",162), ("coverage",500), ("readiness",838)]:
        d.edge(f"to-{name}","evidence",name,[(500,90),(500,135),(x,135),(x,185)])
    d.save()


def set_cell_fill(cell, color):
    shade = OxmlElement("w:shd")
    shade.set(qn("w:fill"), color)
    cell._tc.get_or_add_tcPr().append(shade)


def add_link(paragraph, label, target):
    relationship = paragraph.part.relate_to(target, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "24566D")
    properties.append(color)
    run.append(properties)
    text = OxmlElement("w:t")
    text.text = label
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def inline(paragraph, text):
    pattern = r"(\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*|`[^`]+`)"
    for part in re.split(pattern, text):
        link = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part)
        if link:
            add_link(paragraph, *link.groups())
        elif part.startswith("**") and part.endswith("**"):
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "DejaVu Sans Mono"
            run.font.size = Pt(9)
        else:
            paragraph.add_run(part)


def add_table(doc, rows, column_widths=None):
    count = len(rows[0])
    table = doc.add_table(rows=1, cols=count)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = column_widths or ([2.05, 4.85] if count == 2 else [1.65, 2.80, 2.45])
    for column, width in zip(table.columns, widths):
        column.width = Inches(width)
    for index, row in enumerate(rows):
        cells = table.rows[0].cells if index == 0 else table.add_row().cells
        for cell, value, width in zip(cells, row, widths):
            cell.width = Inches(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.line_spacing = 1.03
            inline(p, value)
            for run in p.runs:
                run.font.size = Pt(10)
                if index == 0:
                    run.font.bold = True
                    run.font.color.rgb = RGBColor.from_string("FFFFFF")
            set_cell_fill(cell, "294D61" if index == 0 else ("F2F5F7" if index % 2 else "FFFFFF"))
            props = cell._tc.get_or_add_tcPr()
            margin = OxmlElement("w:tcMar")
            for side in ["top", "left", "bottom", "right"]:
                element = OxmlElement(f"w:{side}")
                element.set(qn("w:w"), "95")
                element.set(qn("w:type"), "dxa")
                margin.append(element)
            props.append(margin)
        trpr = table.rows[index]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
        if index == 0:
            trpr.append(OxmlElement("w:tblHeader"))
    borders = OxmlElement("w:tblBorders")
    for edge in ["top", "left", "bottom", "right", "insideH", "insideV"]:
        border = OxmlElement(f"w:{edge}")
        for key, value in [("val", "single"), ("sz", "4"), ("color", "D9D9D9")]:
            border.set(qn(f"w:{key}"), value)
        borders.append(border)
    table._tbl.tblPr.append(borders)
    doc.add_paragraph().paragraph_format.space_after = Pt(3)


def build_word(image_dir, source=None, output=None, supplement=False):
    doc = Document()
    # Remove inherited template decorations, including Word's default title rule.
    for element in list(doc.styles.element.iter(qn("w:pBdr"))):
        element.getparent().remove(element)
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(.7)
    section.left_margin = section.right_margin = Inches(.8)
    section.header_distance = section.footer_distance = Inches(.3)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = FONT, Pt(11)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.06
    for name, size in [("Title", 29), ("Subtitle", 15), ("Heading 1", 17), ("Heading 2", 13)]:
        style = doc.styles[name]
        style.font.name, style.font.size = FONT, Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.keep_with_next = True
    for name in ["List Bullet", "List Number"]:
        doc.styles[name].paragraph_format.space_after = Pt(5)
    code_style = doc.styles.add_style("Code Example", 1)
    code_style.font.name, code_style.font.size = "DejaVu Sans Mono", Pt(8.5)
    code_style.paragraph_format.space_after = Pt(0)
    code_style.paragraph_format.line_spacing = 1.0
    code_style.paragraph_format.left_indent = Inches(.08)
    header = section.header.paragraphs[0]
    header.text = "FHIR DATA QUALITY INSPECTOR  |  " + ("INITIAL PROTOTYPE" if supplement else "DESIGN AND IMPLEMENTATION GUIDE")
    header.style = doc.styles["Normal"]
    for run in header.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(0, 0, 0)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("Implementation 0.2  |  " if supplement else "Proposed design 0.1  |  ").font.size = Pt(8)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    lines = (source or ROOT / "fhir-data-quality-inspector-guide.md").read_text().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            doc.add_paragraph(line[2:], "Title")
        elif line.startswith("## "):
            heading = line[3:]
            if re.match(r"\d+ ", heading):
                p = doc.add_paragraph(heading, "Heading 1")
                p.paragraph_format.page_break_before = not supplement and heading.startswith(("1 ", "17 "))
                p.paragraph_format.space_before = Pt(18)
            else:
                doc.add_paragraph(heading, "Subtitle")
        elif line.startswith("!["):
            match = re.fullmatch(r"!\[([^\]]+)\]\(([^)]+)\)", line)
            alt, path = match.groups()
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            shape = p.add_run().add_picture(str(image_dir / (Path(path).stem+".png")), width=Inches(6.85))
            shape._inline.docPr.set("descr", alt)
        elif line.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            for index, code in enumerate(block):
                p = doc.add_paragraph(code, "Code Example")
                p.paragraph_format.keep_with_next = index < len(block)-1
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
        elif line.startswith("| "):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [cell.strip() for cell in lines[i].strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", cell) for cell in cells):
                    rows.append(cells)
                i += 1
            add_table(doc, rows, [3.6, 3.3] if supplement and len(rows[0]) == 2 else None)
            continue
        elif line.startswith("- "):
            inline(doc.add_paragraph(style="List Bullet"), line[2:])
        elif re.match(r"\d+\. ", line):
            # Literal numbers retain restart semantics across multiple independent lists.
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(.18)
            p.paragraph_format.first_line_indent = Inches(-.18)
            inline(p, line)
        else:
            paragraph_lines = [line]
            while i+1 < len(lines) and lines[i+1].strip() and not re.match(r"^(#|\||```|!\[|- |\d+\. )", lines[i+1]):
                i += 1
                paragraph_lines.append(lines[i])
            p = doc.add_paragraph()
            for index, text in enumerate(paragraph_lines):
                inline(p, text.strip())
                if index < len(paragraph_lines)-1:
                    if text.endswith("  "):
                        p.add_run().add_break()
                    else:
                        p.add_run(" ")
            if line.startswith("Figure "):
                for run in p.runs:
                    run.font.size = Pt(9)
                    run.italic = True
        i += 1
    doc.core_properties.title = "FHIR Data Quality Inspector"
    doc.core_properties.subject = "Proof of concept design and implementation guide for CMS iQIES"
    doc.core_properties.author = "FHIR Data Quality Inspector project"
    doc.save(output or ROOT / "fhir-data-quality-inspector-guide.docx")


def main():
    build_diagrams()
    with tempfile.TemporaryDirectory(prefix="inspector-artifacts-") as temp:
        image_dir = Path(temp)
        script = """
const sharp = require('sharp');
const fs = require('fs');
const path = require('path');
(async () => {
  for (const name of ['architecture', 'workflow', 'outcomes']) {
    await sharp(path.join(process.argv[1], name + '.svg'), {density: 240})
      .png().toFile(path.join(process.argv[2], name + '.png'));
  }
})().catch(error => { console.error(error); process.exit(1); });
"""
        subprocess.run([os.environ.get("NODE_BINARY", "node"), "-e", script,
                        str(DIAGRAMS), str(image_dir)], check=True)
        build_word(image_dir)
    print("Created Word guide and three SVG/draw.io diagram pairs")


if __name__ == "__main__":
    main()
