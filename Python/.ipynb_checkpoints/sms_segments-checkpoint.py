"""Эффект SMS по характеристикам клиента. Запуск: python sms_segments.py [папка_CSV].
Зависимости: pandas и numpy. HTML сохраняется рядом со скриптом.
"""
import hashlib
import sys
from pathlib import Path
from html import escape

import numpy as np
import pandas as pd

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r'F:\Innopolis\AI_course\FinalProject\Data')
OUT = Path(__file__).with_name('sms_segments.html')
AGES = ['1–24', '25–34', '35–44', '45–54', '55–64', '65–100', 'Нет данных']
PRICES = ['Q1', 'Q2', 'Q3', 'Q4']


def load_train():
    # Точное воспроизведение NTILE(5), ORDER BY md5(client_id || '-x5-split-v1').
    t = pd.read_csv(DATA / 'uplift_train.csv', dtype={'client_id': str})
    t['sort_key'] = t.client_id.map(lambda x: hashlib.md5((x + '-x5-split-v1').encode()).hexdigest())
    parts = []
    for _, group in t.groupby(['treatment_flg', 'target']):
        q, r = divmod(len(group), 5)
        parts.append(group.sort_values(['sort_key', 'client_id']).head(3*q + min(3, r)))
    train = pd.concat(parts).set_index('client_id')
    clients = pd.read_csv(DATA / 'clients.csv', usecols=['client_id', 'age', 'gender'], dtype={'client_id': str})
    return train.join(clients.set_index('client_id'), validate='one_to_one')


def price_feature(train):
    products = pd.read_csv(DATA / 'products.csv', usecols=['product_id', 'netto'], dtype={'product_id': str})
    weights = products.set_index('product_id', verify_integrity=True).netto
    cols = ['client_id', 'product_id', 'product_quantity', 'purchase_sum', 'trn_sum_from_iss', 'trn_sum_from_red']
    totals = pd.DataFrame(0.0, index=train.index, columns=['amount', 'mass'])
    used = seen = 0
    for block in pd.read_csv(DATA / 'purchases.csv', usecols=cols, dtype={'client_id': str, 'product_id': str}, chunksize=400_000):
        rows = block.loc[block.client_id.isin(train.index) & block.purchase_sum.gt(0)]
        seen += len(rows)
        mass = rows.product_quantity * rows.product_id.map(weights)
        amount = rows.trn_sum_from_red.fillna(rows.trn_sum_from_iss)
        valid = mass.gt(0) & rows.product_quantity.gt(0) & amount.notna() & amount.ge(0)
        used += int(valid.sum())
        subtotal = pd.DataFrame({'amount': amount[valid], 'mass': mass[valid]}).groupby(rows.loc[valid, 'client_id']).sum()
        totals.loc[subtotal.index] += subtotal
    price = totals.amount.div(totals.mass.where(totals.mass.gt(0)))
    return price, used, seen


def stats(group):
    arms = group.groupby('treatment_flg').target.agg(['mean', 'size']).reindex([0, 1])
    n = arms['size'].fillna(0).to_numpy()
    p = arms['mean'].to_numpy()
    delta = 100 * (p[1] - p[0])
    error = 196 * np.sqrt((p * (1-p) / np.maximum(n, 1)).sum())
    return delta, error, int(n[0]), int(n[1])


def dot_plot(data, key, labels):
    rows = [(label, stats(data.loc[data[key].eq(label)])) for label in labels]
    reliable = [s for _, s in rows if min(s[2:]) >= 100]
    bound = max([5] + [abs(d)+e for d,e,_,_ in reliable]) * 1.12
    x = lambda value: 370 + value / bound * 215
    height = 52 + 39 * len(rows)
    out = [f'<svg viewBox="0 0 820 {height}" role="img"><path d="M370 8V{height-28}" stroke="#96a7b3"/>']
    for i, (label, (d, e, n0, n1)) in enumerate(rows):
        y = 27 + i*39
        out.append(f'<text x="4" y="{y+4}">{escape(label)}</text>')
        if min(n0,n1) < 100:
            out.append(f'<text x="170" y="{y+4}">Мало наблюдений ({n0} / {n1})</text>')
            continue
        out.append(f'<g><title>Контроль {n0}, SMS {n1}; 95% ДИ [{d-e:.2f}, {d+e:.2f}] п. п.</title><line x1="{x(d-e)}" x2="{x(d+e)}" y1="{y}" y2="{y}" stroke="#258078" stroke-width="3"/><circle cx="{x(d)}" cy="{y}" r="6" fill="#115650"/></g><text x="615" y="{y+4}">{d:+.2f} [{d-e:+.2f}; {d+e:+.2f}]</text>')
    out.append(f'<text x="350" y="{height-5}">0 п. п.</text></svg>')
    return ''.join(out)


def main():
    data = load_train()
    price, used, seen = price_feature(data)
    valid = price.notna()
    data['price'] = price.fillna(0)  # 0 как служебное значение; маска valid сохраняет различие.
    bands, edges = pd.qcut(price.loc[valid], 4, labels=PRICES, retbins=True)
    data['price_band'] = bands.reindex(data.index)
    age = pd.to_numeric(data.age, errors='coerce')
    data['age_band'] = pd.cut(age.where(age.between(1,100)), [0,24,34,44,54,64,100], labels=AGES[:-1]).cat.add_categories(AGES[-1]).fillna(AGES[-1])
    data['sex'] = data.gender.map({'F':'Женщины', 'M':'Мужчины'}).fillna('Не указан')
    html = ['<!doctype html><meta charset="utf-8"><html lang="ru"><title>Эффект SMS по группам клиентов</title><style>body{max-width:900px;margin:50px auto;padding:0 24px;color:#213744;font:17px/1.5 Arial}h2{margin-top:42px}svg{width:100%;font:15px Arial}td,th{padding:10px;text-align:center}table{border-collapse:separate;width:100%}small{color:#51616d}</style><h1>У кого SMS сильнее меняет вероятность покупки?</h1>',
            f'<p>Обучающая выборка X5 · {len(data):,} клиентов. Каждая точка показывает разницу конверсий SMS и контроля внутри группы в процентных пунктах. Отрезок — приближённый 95%-й интервал этой разницы.</p>']
    for title,key,labels in [('Пол клиента','sex',['Женщины','Мужчины','Не указан']),('Возраст клиента','age_band',AGES),('Цена за единицу нетто','price_band',PRICES)]:
        html += [f'<h2>{title}</h2>',dot_plot(data,key,labels)]
    html += ['<p>Границы ценовых квартилей, от минимума до максимума: ' + ' · '.join(f'{v:.2f}' for v in edges) + '.</p>',
             '<h2>Возраст и цена за единицу нетто</h2><p>Значения — эффект SMS в п. п. Цвет показывает направление и величину. Наведи курсор на ячейку, чтобы увидеть размер групп и интервал.</p><table><tr><th>Возраст</th>'+''.join(f'<th>{p}</th>' for p in PRICES)+'</tr>']
    for a in AGES:
        html.append(f'<tr><th>{a}</th>')
        for q in PRICES:
            d,e,n0,n1 = stats(data.loc[data.age_band.eq(a) & data.price_band.eq(q)])
            if min(n0,n1) < 100:
                html.append(f'<td title="Контроль {n0}, SMS {n1}">—</td>')
            else:
                rgb = '21,137,123' if d>=0 else '220,104,75'
                html.append(f'<td style="background:rgba({rgb},{min(.62,abs(d)/16):.3f})" title="Контроль {n0}, SMS {n1}; 95% ДИ [{d-e:.2f}; {d+e:.2f}]">{d:+.2f}</td>')
        html.append('</tr>')
    html += ['</table><h2>Как рассчитаны показатели</h2>',
             '<p>Цена клиента — сумма стоимостей подходящих товарных строк / сумма (количество × netto). Используются оплаченные чеки до кампании. Приближение стоимости позиции — trn_sum_from_red при наличии, иначе trn_sum_from_iss. Итог чека purchase_sum используется только для фильтра. Единица netto в файле не указана; интерпретация как цены за килограмм требует подтверждения единиц.</p>',
             f'<p>Подходящие строки: {used:,} из {seen:,}. Нулевое количество, отсутствующее либо неположительное netto и отсутствующая либо отрицательная стоимость исключены из обеих сумм. У {int((~valid).sum()):,} клиентов нет оценки цены: для них служебный ноль исключён из ценовых квартилей.</p>',
             '<p>Возраст вне 1–100 лет отнесён к группе «Нет данных». Интервалы рассчитаны нормальным приближением без поправки на множественные сравнения. Группы с менее чем 100 клиентами в любом плече скрыты. Отличия между сегментами — разведочные гипотезы; сравнение требует интервала для разницы эффектов.</p></html>']
    OUT.write_text(''.join(html), encoding='utf-8')
    for key in ['sex','age_band','price_band']:
        for name,group in data.groupby(key,observed=True):
            print(key, name, tuple(round(v,2) for v in stats(group)))
    print('Coverage:',used,seen, int((~valid).sum()), 'clients:',len(data))


if __name__ == '__main__':
    main()
