import argparse
import hashlib
import json
import time
import os
import tempfile
from pathlib import Path
from io import BytesIO
import subprocess
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

BASE = Path(__file__).resolve().parent
SEX = ['Женщины', 'Мужчины', 'Не указан']
AGES = ['1–24', '25–34', '35–44', '45–54', '55–64', '65–100', 'Не указан']

def query(sql, project):
    args = ['docker', 'compose', 'exec', '-T', 'db', 'psql',
            '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-U', 'x5_user', '-d', 'x5']
    command = f'COPY ({sql}) TO STDOUT WITH (FORMAT CSV, HEADER true)'
    proc = subprocess.run(args, cwd=project, input=command.encode('utf-8'), capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode('utf-8', errors='replace'))
    return pd.read_csv(BytesIO(proc.stdout), dtype={'group_code':str, 'client_id':str})

clients_sql = '''
    SELECT client_id, gender,
           CASE WHEN age IS NULL THEN 'Не указан'
                WHEN age <= 24 THEN '1–24' WHEN age <= 34 THEN '25–34'
                WHEN age <= 44 THEN '35–44' WHEN age <= 54 THEN '45–54'
                WHEN age <= 64 THEN '55–64' ELSE '65–100' END AS age_band
    FROM x5_stage1.clients
'''
def from_postgres(project):
    receipts = query(f'''
        WITH clients AS ({clients_sql})
        SELECT c.gender, c.age_band, count(DISTINCT r.client_id) AS buyers,
               count(*) AS receipts, sum(r.receipt_amount) AS amount
        FROM x5_stage1.receipts r JOIN clients c USING (client_id)
        WHERE r.receipt_amount > 0
        GROUP BY c.gender, c.age_band
    ''', project)
    
    groups = query(f'''
        WITH clients AS ({clients_sql}),
        purchases AS (
            SELECT DISTINCT client_id, coalesce(level_2, 'Без группы') AS group_code
            FROM x5_stage1.group_lines
            WHERE quantity > 0
        )
        SELECT c.gender, c.age_band, p.group_code, count(*) AS group_buyers
        FROM purchases p JOIN clients c USING (client_id)
        GROUP BY c.gender, c.age_band, p.group_code
    ''', project)
    people = query('''
    WITH cohort AS (
        SELECT s.client_id, s.split, t.treatment_flg::int AS sms, t.target::int AS bought
        FROM cleaned.client_split s JOIN raw.uplift_train t USING (client_id)
        WHERE s.split IN ('train','validation')
    ), memberships AS (
        SELECT DISTINCT g.client_id, g.level_2
        FROM x5_stage1.group_lines g JOIN cohort c USING (client_id)
        WHERE g.quantity > 0 AND g.level_2 IS NOT NULL
    ), codes AS (
        SELECT client_id, string_agg(level_2, '|' ORDER BY level_2) AS code
        FROM memberships GROUP BY client_id
    )
    SELECT c.*, p.gender, p.age, p.paid_count AS paid_receipt_count, p.avg_paid_receipt,
           DATE '2019-03-18' - p.last_paid_at::date AS days_since_purchase, codes.code
    FROM cohort c JOIN x5_stage1.client_summary p USING (client_id)
    LEFT JOIN codes USING (client_id)
    ORDER BY md5(c.client_id), c.client_id
    ''', project)
    return receipts, groups, people

def analyze(receipts, groups, people):
    """Produce anonymous segment totals and validation curves for the browser."""
    assert people.client_id.is_unique
    people = people.copy()
    people['hash'] = people.client_id.map(lambda x: hashlib.md5(x.encode()).hexdigest())
    people = people.sort_values(['hash','client_id'])
    train = people.loc[people.split.eq('train')].copy()
    val = people.loc[people.split.eq('validation')].copy()
    cols = ['paid_receipt_count','avg_paid_receipt','days_since_purchase']
    probs = []
    for arm in [0,1]:
        subset = train.loc[train.sms.eq(arm)]
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
        m.fit(subset[cols],subset.bought)
        probs.append(m.predict_proba(val[cols])[:,1])
    val['score'] = probs[1]-probs[0]
    def outcome(frame):
        arms = frame.groupby('sms').bought.agg(['size','sum']).reindex([0,1],fill_value=0)
        return [int(arms.loc[i,j]) for i in [0,1] for j in ['size','sum']]
    curves=[]
    for pct in range(5,101,5):
        n = (len(val)*pct+99)//100
        curves.append(dict(pct=pct,model=outcome(val.nlargest(n,'score')),rule=outcome(val.nsmallest(n,'paid_receipt_count')),all=outcome(val)))
    train['age_band']=pd.cut(train.age,[0,24,34,44,54,64,100],labels=AGES[:-1]).astype('string').fillna('Не указан')
    train['check'],edges=pd.qcut(train.avg_paid_receipt,4,labels=['Q1','Q2','Q3','Q4'],retbins=True)
    sms={}
    for col in ['gender','age_band','check']:
        sms[col]={str(k):outcome(v) for k,v in train.groupby(col,observed=True)}
    flags=train[['sms','bought']].join(train.code.fillna('').str.split('|',regex=False).explode().rename('category'),how='inner')
    total=np.array(outcome(train))
    category={}
    for key,sub in flags.loc[flags.category.ne('')].groupby('category'):
        yes=outcome(sub)
        category[str(key)]=[yes,(total-yes).tolist()]
    return dict(receipts=receipts.to_dict('records'),groups=groups.to_dict('records'),sms=sms,category=category,
                edges=edges.tolist(),curves=curves,ages=AGES,sex=SEX,train=len(train),val=len(val))

def save(data):
    target=BASE/'public'/'data.js'
    with tempfile.NamedTemporaryFile('w',dir=target.parent,encoding='utf-8',delete=False) as handle:
        handle.write('window.X5DATA='+json.dumps(data,ensure_ascii=False,allow_nan=False)+';')
        name=handle.name
    os.replace(name,target)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Обновить обезличенные данные из проекта PostgreSQL')
    parser.add_argument('--project',required=True,type=Path,help='Папка исходного compose.yaml с сервисом db')
    args=parser.parse_args()
t0 = time.perf_counter()

receipts, groups, people = from_postgres(args.project)

t1 = time.perf_counter()

data = analyze(receipts, groups, people)

t2 = time.perf_counter()

save(data)

t3 = time.perf_counter()

print(f"Клиентов: {len(people)}")
print(f"Получение данных: {t1-t0:.3f} с")
print(f"Анализ данных: {t2-t1:.3f} с")
print(f"Сохранение: {t3-t2:.3f} с")
print(f"Общее время: {t3-t0:.3f} с")
print('Сводки обновлены. Пересоберите web-контейнер и обновите страницу.')

