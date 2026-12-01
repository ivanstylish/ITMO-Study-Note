"""Append Part 2 to a working copy of the finished Part 1 Word report."""

from copy import deepcopy
from pathlib import Path
import re
import sys

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0,str(ROOT.parent/'Part1/scripts'))
from build_report import add_field, add_table
from report_data import render_part2

REFERENCE = ROOT.parent/'Part1/report/3310_Чжун_Цзяцзюнь_УИР3_часть1_final.docx'
OUTPUT = ROOT.parent/'3310_Чжун_Цзяцзюнь_УИР3.docx'
PART1 = 'Часть 1. Исследование свойств систем массового обслуживания'
PART2 = 'Часть 2. Исследование свойств сетей массового обслуживания'


def set_text(paragraph,text):
    paragraph.runs[0].text = text
    for run in paragraph.runs[1:]:
        run.text = ''


def copy_heading(doc,source,target,level):
    src,dst = (doc.styles[name].element for name in (source,target))
    for tag in ('pPr','rPr'):
        if (child := dst.find(qn(f'w:{tag}'))) is not None:
            dst.remove(child)
        dst.append(deepcopy(src.find(qn(f'w:{tag}'))))
    dst.pPr.find(qn('w:outlineLvl')).set(qn('w:val'),str(level-1))


def normalize_toc(doc):
    for level in range(1,4):
        style_id = f'TOC{level}'
        style = next((s for s in doc.styles if s.style_id==style_id),None)
        if style is None:
            style = doc.styles.add_style(f'toc {level}',WD_STYLE_TYPE.PARAGRAPH)
            style.element.set(qn('w:styleId'),style_id)
        style.font.name = 'Times New Roman'
        style.font.size = Pt(11.5)
        style.paragraph_format.line_spacing = Pt(12.65)
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(0)
        style.paragraph_format.left_indent = Cm(.35*(level-1))
        stops = style.paragraph_format.tab_stops
        stops.clear_all()
        stops.add_tab_stop(Cm(16.5),WD_TAB_ALIGNMENT.RIGHT,WD_TAB_LEADER.DOTS)


def combined_template():
    doc = Document(REFERENCE)
    set_text(doc.paragraphs[10], 'Учебно-исследовательская работа № 3')
    set_text(doc.paragraphs[13], 'Части 1 и 2. Вариант 38/10 для части 2')
    doc.core_properties.title = 'УИР 3. Исследование свойств СМО и СеМО'
    toc = next(p for p in doc.paragraphs if p.text=='Содержание')
    first = next(p for p in doc.paragraphs if p.text=='1. Цель работы')
    body = doc._body._element
    for element in list(body)[body.index(toc._p)+1:body.index(first._p)]:
        body.remove(element)
    field = first.insert_paragraph_before()
    add_field(field,r'TOC \o "1-3" \h \z \u')
    for p in doc.paragraphs:
        if p.style.name=='Heading 2':
            p.style = 'Heading 3'
        elif p.style.name=='Heading 1':
            p.style = 'Heading 2'
    copy_heading(doc,'Heading 2','Heading 3',3)
    copy_heading(doc,'Heading 1','Heading 2',2)
    normalize_toc(doc)
    first.paragraph_format.page_break_before = False
    part = first.insert_paragraph_before(PART1,'Heading 1')
    part.paragraph_format.page_break_before = True
    return doc


def listing(doc,filename):
    code = (ROOT/'results/runs'/Path(filename).stem/filename).read_text(encoding='ascii')
    for line in (line for line in code.splitlines() if line.strip()):
        p = doc.add_paragraph(line,'RCode')
        p.paragraph_format.space_before = Pt(1 if line.startswith('*') else 0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = Pt(9.8)
        p.paragraph_format.keep_with_next = line.startswith('*')
        if p.runs:
            p.runs[0].font.size = Pt(9)


def fit_table(doc,number):
    table = doc.tables[-1]
    weights = {
        4:(1.5,1.4,1,1,1,1,1,1),
        7:(.9,.85,1.45,1.25,1.05,1,.86,.86),
        8:(.68,1.15,1.37,1.37,1.18,1.18,1.05),
        9:(1.25,1.08,1.13,1.08,.82,.80,1.4,.75),
        10:(1.65,.75,1.12,1.10,1.12,1,1),
        11:(1.65,.75,1.12,1.10,1.12,1,1),
    }.get(number)
    if weights:
        section = doc.sections[0]
        width = section.page_width-section.left_margin-section.right_margin
        for i,(column,weight) in enumerate(zip(table.columns,weights,strict=True)):
            column.width = round(width*weight/sum(weights))
            for cell in table.columns[i].cells:
                cell.width = column.width
    if len(table.rows) <= 10:
        for row in list(table.rows)[:-1]:
            for cell in row.cells:
                cell.paragraphs[0].paragraph_format.keep_with_next = True


def append_part2(doc):
    text = render_part2()
    head = doc.add_paragraph(PART2,'Heading 1')
    head.paragraph_format.page_break_before = True
    table_number,figure_number = 0,0
    cells,caption = [],None
    for line in text.splitlines()+['']:
        if line.startswith('|'):
            row = [item.strip() for item in line.strip('|').split('|')]
            if not all(re.fullmatch(r'-+',item) for item in row):
                cells.append(row)
            continue
        if cells:
            assert caption
            index = len(doc.paragraphs)
            add_table(doc,doc,cells,table_number,caption)
            table_number += 1
            set_text(doc.paragraphs[index],f'Таблица 2.{table_number}. {caption}')
            fit_table(doc,table_number)
            cells,caption = [],None
        if line.startswith('<!-- table: '):
            caption = line[12:-4]
        elif line.startswith('<!-- listing: '):
            listing(doc,line[14:-4])
        elif line.startswith(('## ','### ')):
            p = doc.add_paragraph(line.split(' ',1)[1],'Heading 3' if line.startswith('### ') else 'Heading 2')
            if p.text.startswith('Приложение '):
                p.paragraph_format.page_break_before = True
        elif line.startswith('!['):
            caption_text,filename = re.fullmatch(r'!\[(.*)\]\((.*)\)',line).groups()
            figure_number += 1
            label = f'Рисунок 2.{figure_number}. {caption_text}'
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(0)
            width = 15.5 if filename.startswith('gpss_') else 15.2
            pic = p.add_run().add_picture(str(ROOT/'figures'/filename),width=Cm(width))
            pic._inline.docPr.set('descr',label)
            doc.add_paragraph(label,'RCaption').alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif line:
            doc.add_paragraph(line.replace('`',''),'RBody')
    return table_number,figure_number


if __name__=='__main__':
    working = combined_template()
    tables,figures = append_part2(working)
    working.save(OUTPUT)
    print(f'Combined Word report with {tables} tables and {figures} figures in Part 2.')
