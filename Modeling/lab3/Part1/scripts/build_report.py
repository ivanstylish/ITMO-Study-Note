"""Typeset the Russian report source as an editable Word document."""

import argparse
import re
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips
from docx.text.paragraph import Paragraph

from prepare import ROOT


# Table captions and column proportions in report order.
TABLE_LAYOUTS = (
    ('Характеристики входных последовательностей', (2.3, 1, 1.4, 1.4, 1.3, 1.2)),
    ('Сравнение показателей системы 1 в УИР2 и GPSS', (1.4, 1.65, 1.65, 1.3)),
    ('Длительность переходного режима и рекомендуемый объём моделирования', (0.55, 1, 1, 1, 1)),
    ('Характеристики СМО при изменении входного потока', (0.42, 1, 1, 1)),
    ('Характеристики СМО при изменении закона обслуживания', (0.42, 1, 1, 1)),
    ('Характеристики СМО при изменении ёмкости накопителя', (1, 1, 1, 1, 1.35)),
    ('Характеристики СМО при изменении числа приборов', (1, 0.7, 1, 1, 1, 1, 1)),
    ('Форма 1. Параметры выбранных вариантов', (1.6, 0.6, 0.6, 1.1, 1, 1, 1.2, 1)),
    ('Сопоставление результатов GPSS с формулами для M/M/1 и M/G/1', (1.1, 0.65, 1, 1, 1, 1, 1.4)),
    ('Форма 2. Результаты по контрольным точкам варианта tr_a_p_95', (1.1, 1.1, 1, 1, 0.95, 0.95, 1, 1, 1.05, 1.2, 1)),
    ('Характеристики распределений времени ожидания и пребывания', (1.2, 1.25, 1.15, 0.8, 1.1, 1.35)),
)


def add_table(doc, reference, data, index, caption=None):
    submission = caption is not None
    if submission:
        weights = {
            4: (1.4, 1.35, 1.35, 1.08),
            8: (1.65, .58, .67, .88, 1.07, 1.07, 1, 1.08),
            11: (1.12, 1.10, .92, .83, .87, .87, .90, .83, 1.04, .98, .87),
        }.get(len(data[0]), (1,) * len(data[0]))
        p = doc.add_paragraph(f'Таблица {index + 1}. {caption}', 'RCaption')
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(7)
        p.paragraph_format.space_after = Pt(3)
    else:
        caption, weights = TABLE_LAYOUTS[index]
    section = doc.sections[0]
    width = section.page_width.twips - section.left_margin.twips - section.right_margin.twips
    col_widths = [Twips(round(width * weight / sum(weights))) for weight in weights]
    table = doc.add_table(rows=0, cols=len(data[0]))
    table.autofit = False
    for column, col_width in zip(table.columns, col_widths, strict=True):
        column.width = col_width
    for i, row in enumerate(data):
        added = table.add_row()
        trpr = added._tr.get_or_add_trPr()
        trpr.append(OxmlElement('w:cantSplit'))
        if i == 0:
            trpr.append(OxmlElement('w:tblHeader'))
        template_cell = reference.tables[0].cell(int(i > 0), 0)
        for cell, value, col_width in zip(added.cells, row, col_widths, strict=True):
            cell._tc.replace(cell._tc.tcPr, deepcopy(template_cell._tc.tcPr))
            cell.width = col_width
            p = cell.paragraphs[0]
            p.style = 'RCell'
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = not submission or i == 0
            run = p.add_run(value)
            run.bold = i == 0
            if not submission and len(row) >= 8:
                run.font.size = Pt(10)
    if not submission:
        doc.add_paragraph(f'Таблица {index + 1}. {caption}.', 'RCaption')


def apply_reference(doc, reference):
    section = doc.sections[0]._sectPr
    reference_section = reference.sections[0]._sectPr
    for tag in ('pgSz', 'pgMar'):
        name = qn(f'w:{tag}')
        section.replace(section.find(name), deepcopy(reference_section.find(name)))

    defaults = qn('w:docDefaults')
    doc.styles.element.replace(doc.styles.element.find(defaults),
                               deepcopy(reference.styles.element.find(defaults)))
    roles = ('RTitle', 'RHead', 'RBody', 'RCell', 'RCaption', 'RCode')
    for role in roles:
        style = deepcopy(reference.styles[role].element)
        style.find(qn('w:basedOn')).set(qn('w:val'), doc.styles['Normal'].style_id)
        doc.styles.element.append(style)
    # The reference sets 12 pt directly on its body runs.
    doc.styles['RBody'].font.size = Pt(12)
    for level, role in enumerate(('RTitle', 'RHead')):
        outline = OxmlElement('w:outlineLvl')
        outline.set(qn('w:val'), str(level))
        doc.styles[role].element.pPr.append(outline)


def add_cover(doc, reference, final, submission=False):
    cover = [Paragraph(deepcopy(p._p), doc._body) for p in reference.paragraphs[:29]]
    replacements = {
        10: 'УИР №3' if final else 'УИР №3. Предварительный отчёт',
        11: '«Исследование СМО и СеМО»',
        13: 'Часть 1. Исследование свойств систем массового обслуживания',
        20: '____________________________',
    }
    if submission:
        replacements[13] = 'Часть 1. Исследование свойств СМО'
    for index, value in replacements.items():
        paragraph = cover[index]
        paragraph.runs[0].text = value
        for run in paragraph.runs[1:]:
            run.text = ''

    number = Paragraph(deepcopy(cover[19]._p), doc._body)
    number._p.attrib.pop(qn('w14:paraId'), None)
    number.runs[0].text = 'Табельный номер: '
    number.add_run('407959').font.size = Pt(14)
    cover.insert(19, number)
    del cover[24]  # Reuse a blank cover line to preserve the city/year position.
    for paragraph in cover:
        if submission and not paragraph.text:
            paragraph.paragraph_format.line_spacing = Pt(15)
        doc._body._element.insert_element_before(paragraph._p, 'w:sectPr')


def build(final, output=None):
    report = ROOT/'report'
    source = (report/'report_RU.md').read_text(encoding='utf-8')
    reference = Document(ROOT.parent.parent/'lab2'/'3310_Чжун_Цзяцзюнь_УИР2.docx')
    doc = Document()
    doc.core_properties.author = 'Чжун Цзяцзюнь'
    doc.core_properties.title = 'УИР № 3. Часть 1. Исследование свойств СМО'
    doc.styles['Normal'].font.name = 'Times New Roman'
    apply_reference(doc, reference)
    add_cover(doc, reference, final)
    in_code = False
    table = []
    table_index = 0
    for line in source.splitlines():
        if line.startswith('|'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            if not all(re.fullmatch(r'-+', c) for c in cells):
                table.append(cells)
            continue
        if table:
            add_table(doc, reference, table, table_index)
            table_index += 1
            table = []
        if line.startswith('```'):
            in_code = not in_code
        elif in_code:
            p = doc.add_paragraph(line, 'RCode')
            p.paragraph_format.space_after = Pt(0)
        elif line.startswith('## '):
            title = line[3:]
            chapter = int(title.split('.')[0])
            if chapter in (1, 4):
                group = doc.add_paragraph('Задание' if chapter == 1 else 'Выполнение', 'RTitle')
                if chapter == 1:
                    group.paragraph_format.page_break_before = True
            doc.add_paragraph(title, 'RHead' if chapter <= 5 else 'RTitle')
        elif line == '<!-- page -->':
            doc.add_page_break()
        elif line.startswith('!['):
            caption, image = re.fullmatch(r'!\[(.*)\]\((.*)\)', line).groups()
            pic = doc.add_picture(str(report/image), width=Cm(15.2))
            pic._inline.docPr.set('descr', caption)
            figure = doc.paragraphs[-1]
            figure.style = 'RBody'
            figure.alignment = WD_ALIGN_PARAGRAPH.CENTER
            figure.paragraph_format.keep_with_next = True
            figure.paragraph_format.space_after = Pt(0)
            doc.add_paragraph(caption, 'RCaption')
        elif line and not line.startswith('# '):
            p = doc.add_paragraph(line, 'RHead' if line == 'Источники' else 'RBody')
            if line.startswith(('Форма ', 'Источники')):
                p.paragraph_format.keep_with_next = True
    title = '3310_Чжун_Цзяцзюнь_УИР3_часть1'
    doc.save(output or report/(title + ('' if final else '_предварительный') + '.docx'))


def add_field(paragraph, code):
    begin = OxmlElement('w:fldChar')
    begin.set(qn('w:fldCharType'), 'begin')
    paragraph.add_run()._r.append(begin)
    instruction = OxmlElement('w:instrText')
    instruction.set(qn('xml:space'), 'preserve')
    instruction.text = f' {code} '
    paragraph.add_run()._r.append(instruction)
    for kind in ('separate', 'end'):
        character = OxmlElement('w:fldChar')
        character.set(qn('w:fldCharType'), kind)
        paragraph.add_run()._r.append(character)


def submission_styles(doc):
    section = doc.sections[0]
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(1.5)
    section.footer_distance = Cm(.85)
    section.different_first_page_header_footer = True

    styles = doc.styles
    for name, size in (('Normal', 14), ('RBody', 14), ('RCell', 11), ('RCaption', 12),
                       ('Heading 1', 16), ('Heading 2', 14)):
        style = styles[name]
        style.font.name = 'Times New Roman'
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        font = style.element.rPr.rFonts
        for attribute in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
            font.attrib.pop(qn(f'w:{attribute}'), None)
    body = styles['RBody'].paragraph_format
    body.line_spacing = 1.5
    body.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    body.first_line_indent = Cm(1.25)
    body.space_after = Pt(3)
    body.space_before = Pt(0)
    body.widow_control = True
    body.keep_with_next = False
    for name in ('Heading 1', 'Heading 2'):
        styles[name].font.bold = True
        fmt = styles[name].paragraph_format
        fmt.first_line_indent = Cm(0)
        fmt.line_spacing = 1.15
        fmt.space_before = Pt(10)
        fmt.space_after = Pt(4)
        fmt.keep_with_next = True
        fmt.keep_together = True
    cell = styles['RCell'].paragraph_format
    cell.line_spacing = 1
    cell.space_before = cell.space_after = Pt(1)
    cell.first_line_indent = Cm(0)
    code = styles['RCode'].paragraph_format
    code.line_spacing = 1
    code.space_after = code.space_before = Pt(0)
    caption = styles['RCaption'].paragraph_format
    caption.line_spacing = 1
    caption.first_line_indent = Cm(0)
    caption.space_before = Pt(3)
    caption.space_after = Pt(7)
    caption.keep_together = True


def build_submission(output=None):
    report = ROOT/'report'
    source = (report/'report_RU_final.md').read_text(encoding='utf-8')
    reference = Document(ROOT.parent.parent/'lab2'/'3310_Чжун_Цзяцзюнь_УИР2.docx')
    doc = Document()
    doc.core_properties.author = 'Чжун Цзяцзюнь'
    doc.core_properties.title = 'УИР № 3. Часть 1. Исследование свойств СМО'
    apply_reference(doc, reference)
    submission_styles(doc)
    add_cover(doc, reference, final=True, submission=True)
    footer = doc.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_field(footer, 'PAGE')

    toc = doc.add_paragraph('Содержание')
    toc.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc.paragraph_format.page_break_before = True
    toc.runs[0].font.size = Pt(16)
    toc.runs[0].bold = True
    add_field(doc.add_paragraph(), r'TOC \o "1-2" \h \z \u')

    in_code = False
    caption, table = None, []
    table_index, figure_index = 0, 0
    for line in source.splitlines() + ['']:
        if line.startswith('|') and not in_code:
            cells = [c.strip() for c in line.strip('|').split('|')]
            if not all(re.fullmatch(r'-+', c) for c in cells):
                table.append(cells)
            continue
        if table:
            if caption is None:
                raise ValueError(f'Table {table_index + 1} has no caption')
            add_table(doc, reference, table, table_index, caption)
            table_index += 1
            caption, table = None, []
        if line.startswith('```'):
            in_code = not in_code
        elif in_code:
            doc.add_paragraph(line, 'RCode')
        elif line.startswith('<!-- table: '):
            caption = line[12:-4]
        elif line.startswith(('## ', '### ')):
            level = 2 if line.startswith('###') else 1
            title = line.split(' ', 1)[1]
            p = doc.add_paragraph(title, f'Heading {level}')
            if title.startswith(('1. ', 'Приложение ')):
                p.paragraph_format.page_break_before = True
        elif line.startswith('!['):
            name, filename = re.fullmatch(r'!\[(.*)\]\((.*)\)', line).groups()
            figure_index += 1
            label = f'Рисунок {figure_index}. {name}'
            figure = doc.add_paragraph()
            figure.alignment = WD_ALIGN_PARAGRAPH.CENTER
            figure.paragraph_format.keep_with_next = True
            figure.paragraph_format.space_before = Pt(4)
            figure.paragraph_format.space_after = Pt(0)
            pic = figure.add_run().add_picture(str(report/filename), width=Cm(16 if filename.startswith('assets/') else 12.7))
            pic._inline.docPr.set('descr', label)
            p = doc.add_paragraph(label, 'RCaption')
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif line:
            doc.add_paragraph(line.replace('`', ''), 'RBody')
    doc.save(output or report/'3310_Чжун_Цзяцзюнь_УИР3_часть1_final.docx')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--final', action='store_true')
    parser.add_argument('--submission', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.submission:
        build_submission(args.output)
    else:
        build(args.final, args.output)
