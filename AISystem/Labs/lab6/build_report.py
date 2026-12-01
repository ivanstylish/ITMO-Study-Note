"""Build the Russian Lab 6 report from preserved experiment results."""
import csv
import json
import re
from copy import deepcopy
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from lxml import etree

from mnist_lab.data import ROOT


def math(tag, *parts, value=None):
    element = OxmlElement('m:' + tag)
    if value is not None:
        element.set(qn('m:val'), value)
    for part in parts:
        if isinstance(part, str):
            run = OxmlElement('m:r')
            text = OxmlElement('m:t')
            text.set(qn('xml:space'), 'preserve')
            text.text = part
            run.append(text)
            element.append(run)
        else:
            element.append(deepcopy(part))
    return element


def sub(base, index):
    return math('sSub', math('e', base), math('sub', index))


def sup(base, power):
    return math('sSup', math('e', base), math('sup', power))


def frac(numerator, denominator):
    return math('f', math('num', *numerator), math('den', *denominator))


def hat(letter):
    return math('acc', math('accPr', math('chr', value='̂')), math('e', letter))


def summation(index, *term):
    return math('nary', math('naryPr', math('chr', value='∑'), math('limLoc', value='subSup'),
                             math('supHide', value='1')), math('sub', index), math('sup'), math('e', *term))


def ru(number, digits=4):
    return f'{number:.{digits}f}'.replace('.', ',')


def percent(value):
    return ru(100 * value, 2) + ' %'


def build():
    output, qa = ROOT / 'output', ROOT / '_qa'
    qa.mkdir(exist_ok=True)
    summary = json.loads((output / 'summary.json').read_text(encoding='utf-8'))
    drawings = json.loads((output / 'drawings.json').read_text(encoding='utf-8'))
    backup = ROOT / 'Лабораторная_работа_6_до_правок.docx'
    final = ROOT / 'Лабораторная_работа_6.docx'
    doc = Document(backup)
    body = doc._element.body
    appendix = []
    in_appendix = False
    for child in list(body)[26:-1]:
        if ''.join(child.itertext()).startswith('ПРИЛОЖЕНИЕ КОД'):
            in_appendix = True
        if in_appendix:
            appendix.append(deepcopy(child))
        body.remove(child)
    assert appendix, 'The backup must contain the original code appendix.'

    for role, size in [('Body', 12), ('Heading', 14), ('Subheading', 12), ('Caption', 10), ('Code', 8), ('Table', 9)]:
        name = 'Lab6 ' + role
        style = doc.styles[name] if name in doc.styles else doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles['Normal']
        style.font.name = 'Consolas' if role == 'Code' else 'Times New Roman'
        style.font.size = Pt(size)
        style.font.bold = role in ('Heading', 'Subheading')
        fmt = style.paragraph_format
        fmt.line_spacing = 1.15 if role == 'Body' else 1
        fmt.space_after = Pt(0 if role in ('Code', 'Table') else 5)
        fmt.space_before = Pt(8 if role in ('Heading', 'Subheading') else 0)
        fmt.first_line_indent = Cm(1.25 if role == 'Body' else 0)
        if role == 'Code':
            fmt.left_indent = Cm(0.35)
            fmt.first_line_indent = Cm(-0.35)
        fmt.widow_control = role != 'Code'
        fmt.keep_with_next = role in ('Heading', 'Subheading')
        if role in ('Heading', 'Subheading'):
            outline = OxmlElement('w:outlineLvl')
            outline.set(qn('w:val'), '0' if role == 'Heading' else '1')
            style._element.get_or_add_pPr().append(outline)

    def para(text='', role='Body'):
        p = doc.add_paragraph(text, 'Lab6 ' + role)
        p.alignment = {'Body': WD_ALIGN_PARAGRAPH.JUSTIFY, 'Caption': WD_ALIGN_PARAGRAPH.CENTER}.get(
            role, WD_ALIGN_PARAGRAPH.LEFT)
        return p

    def heading(text, new_page=False, level=1):
        p = para(text, 'Heading' if level == 1 else 'Subheading')
        p.paragraph_format.page_break_before = new_page

    def equation(*parts):
        p = para('', 'Caption')
        p.style = doc.styles['Lab6 Body']
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1
        p._p.append(math('oMathPara', math('oMathParaPr', math('jc', value='center')), math('oMath', *parts)))

    def picture(name, caption, width=16.5):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(output / 'figures' / name), width=Cm(width))
        para(caption, 'Caption')

    def table(headers, rows, widths):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = 'Table Grid'
        t.autofit = False
        for col, width in zip(t.columns, widths, strict=True):
            col.width = Cm(width)
        for index, values in enumerate([headers, *rows]):
            row = t.rows[0] if index == 0 else t.add_row()
            tr_pr = row._tr.get_or_add_trPr()
            tr_pr.append(OxmlElement('w:cantSplit'))
            if index == 0:
                tr_pr.append(OxmlElement('w:tblHeader'))
            for i, (cell, width, value) in enumerate(zip(row.cells, widths, values, strict=True)):
                cell.width = Cm(width)
                p = cell.paragraphs[0]
                p.style = doc.styles['Lab6 Table']
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 0 or i == 0 else WD_ALIGN_PARAGRAPH.RIGHT
                run = p.add_run(str(value))
                run.bold = index == 0

    experiments = summary['experiments']
    history = {}
    for item in experiments:
        with (output / f"history_{item['name']}.csv").open(encoding='utf-8', newline='') as stream:
            rows = [{key: (int(value) if key == 'epoch' else float(value)) for key, value in row.items()}
                    for row in csv.DictReader(stream)]
        best = max(rows, key=lambda row: (row['val_accuracy'], -row['val_loss']))
        assert len(rows) == summary['epochs'] and best == item['best']
        history[item['name']] = {row['epoch']: row for row in rows}
    winner = max(experiments, key=lambda item: (item['best']['val_accuracy'], -item['best']['val_loss']))
    assert winner['name'] == summary['winner']
    confusion = np.loadtxt(output / 'confusion_matrix.csv', delimiter=',', dtype=int)
    labels, predictions = np.loadtxt(output / 'test_predictions.csv', delimiter=',', skiprows=1, dtype=int).T
    counted = np.zeros((10, 10), dtype=int)
    np.add.at(counted, (labels, predictions), 1)
    correct_test = int(confusion.trace())
    count_test = summary['test_size']
    assert np.array_equal(confusion, counted) and confusion.sum() == count_test
    assert count_test - correct_test == summary['errors'] and correct_test/count_test == summary['test_accuracy']

    heading('1. Цель работы', True)
    para('Реализовать полносвязную нейронную сеть для распознавания рукописных цифр MNIST, проверить обратное распространение, сравнить четыре архитектуры и подготовить модель к работе с внешними изображениями.')
    heading('2. Теоретические сведения')
    heading('2.1. Прямой и обратный проход', level=2)
    para('Слой Flatten преобразует изображение в вектор. Полносвязный слой вычисляет выход Y по входу X, весам W и смещению b. При обратном проходе он получает градиент G по выходу и использует сохранённый X.')
    equation('Y = XW + b,    ', sub('∇', 'X'), ' L = G', sup('W', 'T'), ',    ',
             sub('∇', 'W'), ' L = ', sup('X', 'T'), 'G,    ', sub('∇', 'b'), ' L = ', summation('i', sub('G', 'i'), '.'))
    para('Слой ReLU пропускает положительные значения. В коде производная в нуле равна нулю. Градиенты последовательно передаются от выходного слоя к входному.')
    equation('ReLU(x) = max(0, x),    ReLU′(x) = ', sub('𝟙', 'x > 0'), '.')
    heading('2.2. Softmax и функция потерь', level=2)
    para('Для численной устойчивости из логитов каждого объекта вычитается их максимум. Функция потерь усредняется по N объектам. Матрица Y содержит метки в кодировке one-hot.')
    equation(sub('s', 'ij'), ' = ', sub('z', 'ij'), ' − ', sub('max', 'k'), ' ', sub('z', 'ik'),
             ',    ', sub('p', 'ij'), ' = ', frac(('exp(', sub('s', 'ij'), ')'), (summation('k', 'exp(', sub('s', 'ik'), ')'),)), '.')
    equation('L = −', frac(('1',), ('N',)), ' ', summation('i', summation('j', sub('y', 'ij'), ' log ', sub('p', 'ij'))),
             ',    ', sub('∇', 'Z'), ' L = ', frac(('P − Y',), ('N',)), '.')
    heading('2.3. Инициализация и Dropout', level=2)
    para('Инициализация He использует число входов d. Во время обучения инвертированный Dropout с вероятностью q обнуляет часть активаций и масштабирует остальные. При оценке слой пропускает активации без изменений.')
    equation(sub('W', 'ij'), ' ∼ 𝒩(0, ', frac(('2',), ('d',)), '),    b = 0,    M ∼ Bernoulli(1 − q),    H′ = ',
             frac(('H ⊙ M',), ('1 − q',)), '.')
    heading('2.4. Adam и доля правильных ответов', True, level=2)
    para('Adam хранит первый и второй моменты градиента для каждого параметра. Номер шага t увеличивается один раз на мини-батч. Используются α = 0,001, β₁ = 0,9, β₂ = 0,999 и ε = 10⁻⁸.')
    equation(sub('m', 't'), ' = ', sub('β', '1'), sub('m', 't−1'), ' + (1 − ', sub('β', '1'), ')', sub('g', 't'),
             ',    ', sub('v', 't'), ' = ', sub('β', '2'), sub('v', 't−1'), ' + (1 − ', sub('β', '2'), ')', sup(sub('g', 't'), '2'), '.')
    equation(sub(hat('m'), 't'), ' = ', frac((sub('m', 't'),), ('1 − ', sup(sub('β', '1'), 't'))),
             ',    ', sub(hat('v'), 't'), ' = ', frac((sub('v', 't'),), ('1 − ', sup(sub('β', '2'), 't'))),
             ',    θ ← θ − α', frac((sub(hat('m'), 't'),), (math('rad', math('radPr', math('degHide', value='1')),
                                                                  math('deg'), math('e', sub(hat('v'), 't'))), ' + ε')), '.')
    para('Accuracy равна доле верных прогнозов. В матрице ошибок строки соответствуют истинным цифрам, столбцы — предсказанным.')
    equation('Accuracy = ', frac((summation('i', sub('𝟙', 'ŷᵢ = yᵢ')),), ('N',)), '.')
    heading('3. Подготовка данных MNIST')
    para('Использованы оригинальные IDX-файлы MNIST из зеркала CVDF. Заголовок читается в порядке big-endian. Загрузчик проверяет сигнатуры 2051 для изображений и 2049 для меток, размеры, длину данных и метки от 0 до 9.')
    para('Официальные изображения имеют формы (60 000, 28, 28) и (10 000, 28, 28), векторы меток — (60 000,) и (10 000,). При seed = 42 исходные 60 000 объектов разделены на 54 000 для обучения и 6 000 для валидации. Пиксели переведены в float32 и делятся на 255. Метка превращается в вектор из десяти элементов с единицей на позиции класса.')
    para('Таблица 1 — Число объектов каждого класса по выборкам', 'Caption').paragraph_format.keep_with_next = True
    table(['Выборка', *range(10)], [[label, *summary[field]] for label, field in
          [('Train', 'train_classes'), ('Val', 'val_classes'), ('Test', 'test_classes')]], [2.5]+[1.42]*10)
    picture('classes.png', 'Рисунок 1 — Распределение классов в исходной обучающей выборке', 13.5)
    # Extract only the core image branch without changing the source.
    idx_source = (ROOT / 'mnist_lab/data.py').read_text(encoding='utf-8')
    excerpt = idx_source.split("    magic, count = ", 1)[1].split('    if magic == 2049:', 1)[0]
    heading('3.1. Примеры изображений и чтение IDX', True, level=2)
    picture('examples.png', 'Рисунок 2 — Первые 25 изображений MNIST с истинными метками', 10.4)
    para('Ключевой фрагмент read_idx после распаковки gzip и проверки первых восьми байтов.').paragraph_format.keep_with_next = True
    for line in ('    magic, count = ' + excerpt).rstrip().splitlines():
        para(line, 'Code')
    heading('4. Реализация нейронной сети')
    para('Классы Linear, ReLU, Flatten и Dropout выполняют прямой и обратный проходы, SoftmaxWithLoss вычисляет функцию потерь и градиент по логитам. Network последовательно вызывает слои, а Adam обновляет веса и смещения после обратного прохода. Исходный код приведён в приложении.')
    para('На каждой эпохе перемешиваются индексы обучающей выборки. На мини-батче размера 128 выполняются прямой проход, расчёт потерь, обратный проход и шаг Adam. После эпохи потери и accuracy измеряются на полных train и val без Dropout. Контрольная точка сохраняется по максимальной val accuracy, при равенстве выбирается меньшая val loss.')
    heading('5. Проверка градиентов', True)
    para('В test_mnist.py используется центральная разность с шагом h = 10⁻⁵. Для Linear(3, 2) сравниваются dX, dW и db скалярной функции, полученной суммированием произведения выхода слоя и фиксированного входящего градиента. В сети 3→4→10 с ReLU на двух объектах сравниваются все веса и смещения по градиенту кросс-энтропии. Расчёты выполнены в float64, Dropout отключён.')
    equation(frac(('∂F',), ('∂', sub('θ', 'i'))), ' ≈ ',
             frac(('F(θ + h', sub('e', 'i'), ') − F(θ − h', sub('e', 'i'), ')'), ('2h',)), '.')
    equation(sub('r', 'rel'), ' = ', frac(('‖', sub('g', 'ana'), ' − ', sub('g', 'num'), '‖'),
                                   ('max(‖', sub('g', 'ana'), '‖ + ‖', sub('g', 'num'), '‖, ', sub('ε', '64'), ')')), '.')
    para('Для прохождения требуется относительная ошибка не выше 10⁻⁷ и выполнение assert_allclose с абсолютным допуском 10⁻⁸ и стандартным относительным допуском NumPy. ε₆₄ — машинный эпсилон float64.')
    checks = re.findall(r'^GRADIENT (\S+) relative=(\S+) threshold=(\S+) (PASS|FAIL)$',
                        (output / 'gradient_check.txt').read_text(encoding='utf-8-sig'), re.M)
    assert len(checks) == 7 and all(float(error) <= float(limit) and status == 'PASS' for _, error, limit, status in checks)
    para('Таблица 2 — Измеренные относительные ошибки', 'Caption').paragraph_format.keep_with_next = True
    table(['Градиент', 'Относительная ошибка', 'Порог', 'Итог'],
          [[name, error.replace('.', ','), limit, status] for name, error, limit, status in checks], [4.2, 5, 3.5, 4])
    heading('6. Эксперименты с архитектурой', True)
    para('Все модели обучались 15 эпох с одинаковым разбиением, seed = 42, мини-батчем 128 и шагом Adam 0,001. Число параметров включает веса и смещения всех Linear. Время включает обучение, оценку, сохранение истории и построение кривых в данном запуске.')
    comparisons = []
    for item in experiments:
        widths = item['widths']
        with np.load(output / f"model_{item['name']}.npz", allow_pickle=False) as weights:
            size = sum(weights[k].size for k in weights.files if k != 'metadata')
        assert size == sum((left+1)*right for left,right in zip(widths, widths[1:]))
        best = item['best']
        comparisons.append([item['name'], '→'.join(map(str, widths)), f'{size:,}'.replace(',', ' '),
                            ru(item['dropout'], 1), best['epoch'], percent(best['train_accuracy']),
                            percent(best['val_accuracy']), ru(best['val_loss']), ru(item['seconds'], 1)])
    para('Таблица 3 — Результаты лучших эпох четырёх моделей', 'Caption').paragraph_format.keep_with_next = True
    table(['Модель', 'Архитектура', 'Парам.', 'Dropout', 'Эпоха', 'Train accuracy', 'Val accuracy', 'Val loss', 'Время, с'],
          comparisons, [1.60, 3.45, 1.60, 1.70, 1.45, 1.90, 1.90, 1.40, 1.55])

    def loss(model, epoch, split):
        return ru(history[model][epoch][split + '_loss'])

    analysis = {
        'A': f'У базовой модели val accuracy выросла с 93,40 % на эпохе 1 до 97,90 % на эпохе 13. К эпохе 15 train loss снизилась с {loss("A", 13, "train")} до {loss("A", 15, "train")}, а val loss выросла с {loss("A", 13, "val")} до {loss("A", 15, "val")}. Такое расхождение указывает на позднее переобучение.',
        'B': f'Увеличение ширины со 128 до 256 нейронов подняло лучшую val accuracy с 97,90 % до 97,98 %. С эпохи 11 до 15 train loss снизилась с {loss("B", 11, "train")} до {loss("B", 15, "train")}, а val loss выросла с {loss("B", 11, "val")} до {loss("B", 15, "val")}. Преимущество в точности невелико, а позднее переобучение сохраняется.',
        'C': f'Второй скрытый слой не повысил лучшую val accuracy относительно B (97,95 % против 97,98 %). С эпохи 4 до 15 train loss снизилась с {loss("C", 4, "train")} до {loss("C", 15, "train")}, а val loss выросла с {loss("C", 4, "val")} до {loss("C", 15, "val")}. На эпохах 12 и 13 val accuracy составила {percent(history["C"][12]["val_accuracy"])} и {percent(history["C"][13]["val_accuracy"])}. Валидационная кривая заметно колеблется.',
        'D': f'При той же глубине Dropout 0,2 улучшил лучшую val accuracy с 97,95 % до 98,08 %. На эпохе 15 val loss у D ниже, чем у C ({loss("D", 15, "val")} против {loss("C", 15, "val")}), хотя train loss выше ({loss("D", 15, "train")} против {loss("C", 15, "train")}). Это согласуется с ослаблением переобучения в данном запуске. По val accuracy выбрана эпоха 12. Минимум val loss у D достигнут на эпохе 10 ({loss("D", 10, "val")}).'
    }
    for i, item in enumerate(experiments, 1):
        name = item['name']
        heading(f'6.{i}. Модель {name}', name == 'C', level=2)
        picture(f'curves_{name}.png', f'Рисунок {i+2} — Потери и accuracy модели {name} на train и val', 16)
        para(analysis[name])
    para('Результаты описывают одно разбиение и один seed. Разброс между повторными запусками не измерялся.')

    heading('7. Оценка лучшей модели', True)
    para(f'Модель {winner["name"]} выбрана по наибольшей val accuracy ({percent(winner["best"]["val_accuracy"])} на эпохе {winner["best"]["epoch"]}). У модели B на её лучшей эпохе val loss ниже. Официальный тест использован после выбора модели.')
    test_count = f'{count_test:,}'.replace(',', ' ')
    diagonal = f'{correct_test:,}'.replace(',', ' ')
    para(f'Из {test_count} изображений правильно распознаны {diagonal}. Это сумма диагонали матрицы ошибок. Число ошибок равно {summary["errors"]}, accuracy составляет {percent(summary["test_accuracy"])}, test loss равна {ru(summary["test_loss"])}.')
    picture('confusion.png', 'Рисунок 7 — Матрица ошибок на официальной тестовой выборке', 11.5)
    off = confusion.copy()
    np.fill_diagonal(off, 0)
    pairs = sorted(((off[i,j], i,j) for i,j in zip(*np.nonzero(off)) if off[i,j] >= 6), reverse=True)
    para('Не менее шести раз встречаются ошибки ' + ', '.join(f'{i}→{j} ({n})' for n,i,j in pairs) + '.')
    heading('7.1. Примеры ошибок', level=2)
    picture('errors.png', 'Рисунок 8 — Первые 12 ошибок в порядке следования тестовых изображений', 12.5)
    para('На рисунке 8 у одного из примеров 2→7 верхний штрих почти горизонтальный, а нижний уходящий штрих короткий. У примера 5→3 слабее заметен верхний горизонтальный штрих и выделяется нижний изгиб. Эти особенности могут объяснить сходство с предсказанными классами. Причины для всех ошибок этих пар отдельно не проверялись.')

    heading('8. Распознавание внешних изображений', True)
    para('Изображение переводится в оттенки серого. Полярность определяется по интенсивности границы. Область цифры обрезается, пропорционально масштабируется до 20 пикселей по длинной стороне и размещается на холсте 28×28. Цифра сдвигается так, чтобы её центр масс был близок к центру холста. Интенсивности делятся на 255. Модель возвращает предсказанный класс и десять вероятностей Softmax.')
    correct_drawings = sum(r['true'] == r['predicted'] for r in drawings)
    pairs = ', '.join(f"{r['true']}→{r['predicted']}" for r in drawings)
    para(f'До защиты проведена самостоятельная проверка на рисунках из Paint. Получены {pairs}, верны {correct_drawings} ответа из {len(drawings)}. Это результат предварительной проверки. Результат официальной защиты будет записан после попыток с рисунками преподавателя.')
    para('Таблица 4 — Вероятности Softmax по классам для трёх рисунков, %', 'Caption').paragraph_format.keep_with_next = True
    table(['Ист.', 'Прогноз', *range(10)], [[r['true'], r['predicted'], *[ru(100*p,2) for p in r['probabilities']]]
          for r in drawings], [1.2, 1.7]+[1.37]*10)
    para('В рисунке цифры 6 лидируют классы 5 (31,58 %) и 6 (27,56 %). Разница в 4,02 процентного пункта указывает на слабое разделение этих классов для данного изображения. Тонкие штрихи после уменьшения выглядят бледнее. Их вклад в ошибку остаётся гипотезой и требует отдельного сравнения.')
    for i, drawing in enumerate(drawings, 9):
        picture(drawing['figure'], f"Рисунок {i} — Исходный рисунок {drawing['true']}, предобработка и прогноз {drawing['predicted']}", 15.7)
    heading('8.1. Воспроизведение на защите', level=2)
    para('В defense.ipynb выполнить импорт и загрузить output/best_model.npz. В переменной IMAGE_PATH указать путь к рисунку преподавателя. Выполнить ячейки выбора файла, предобработки и распознавания. Показать оригинал, изображение 28×28, предсказанный класс и вероятности всех десяти классов. Для следующей попытки изменить путь и повторить эти ячейки с уже загруженными весами. Записать истинную цифру и прогноз каждой попытки.')

    heading('9. Выводы')
    para('В данном запуске увеличение ширины немного повысило максимальную валидационную точность. Добавление второго скрытого слоя её не повысило и сопровождалось колебаниями валидационной кривой. Dropout уменьшил расхождение потерь относительно модели без Dropout при той же глубине. Модель D выбрана по максимальной валидационной точности и правильно распознала 98,24 % официальных тестовых изображений.')
    para('На собственных рисунках получены два верных ответа из трёх. Ошибка 6→5 показывает ограничение переноса оценки MNIST на внешний почерк. Масштабирование и контраст определяют вид входного изображения. Влияние ослабления тонких штрихов на ошибку предстоит проверить отдельно.')
    para('Использованы задание «ЛР6 Нейронная сеть MNIST», оригинальные IDX-файлы из зеркала CVDF (storage.googleapis.com/cvdf-datasets/mnist) и результаты в каталоге output.', 'Caption')

    heading('Приложение. Исходный код', True)
    for fragment in appendix:
        if ''.join(fragment.itertext()).startswith('ПРИЛОЖЕНИЕ КОД'):
            filename = ''.join(fragment.itertext()).split()[-1].lower()
            heading('Листинг ' + filename, filename != 'layers.py', level=2)
        else:
            body.insert(len(body)-1, fragment)

    authored = qa / 'revised_authored.docx'
    doc.save(authored)
    editable = {'word/document.xml', 'word/_rels/document.xml.rels', 'word/styles.xml', '[Content_Types].xml'}
    staged = qa / 'revised_verified.docx'
    with ZipFile(backup) as original, ZipFile(authored) as draft, ZipFile(staged, 'w', ZIP_DEFLATED) as target:
        for name in original.namelist():
            target.writestr(name, draft.read(name) if name in editable else original.read(name))
        for name in draft.namelist():
            if name not in original.namelist():
                target.writestr(name, draft.read(name))
    with ZipFile(backup) as original, ZipFile(staged) as revised:
        before = etree.fromstring(original.read('word/document.xml')).find(qn('w:body'))
        after = etree.fromstring(revised.read('word/document.xml')).find(qn('w:body'))
        canonical = lambda node: etree.tostring(node, method='c14n')
        assert all(canonical(a) == canonical(b) for a,b in zip(before[:26], after[:26], strict=True))
        assert canonical(before[-1]) == canonical(after[-1])
        assert len(list(after.iter(qn('m:oMath')))) >= 10
        for name in original.namelist():
            if name.startswith('word/media/'):
                assert sha256(original.read(name)).digest() == sha256(revised.read(name)).digest()
    print(staged)
    return staged


if __name__ == '__main__':
    # Publish only after the structural checks have passed.
    build().replace(ROOT / 'Лабораторная_работа_6.docx')

