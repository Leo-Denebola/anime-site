import os
from prometheus_flask_exporter import PrometheusMetrics
from flask import Flask, request, jsonify
from prometheus_client import Gauge
import psycopg
from psycopg.rows import dict_row
app=Flask(__name__)
metrics = PrometheusMetrics(app)
app.config['MAX_CONTENT_LENGTH']=4*1024*1024

def db(): return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row)
# PostgreSQL 연결 상태 메트릭
db_status = Gauge(
    'anime_db_connection_status',
    'PostgreSQL connection status'
)

def check_db_connection():
    try:
        with psycopg.connect(
            os.environ['DATABASE_URL'],
            connect_timeout=3
        ) as conn:
            conn.execute('SELECT 1')
        return 1
    except Exception:
        return 0

db_status.set_function(check_db_connection)

@app.get('/api/health')
def health():
    with db() as c: c.execute('SELECT 1')
    return jsonify(status='ok')
@app.route('/api/<kind>',methods=['GET','POST'])
@app.route('/api/<kind>/<int:id>',methods=['PUT','DELETE'])
def records(kind,id=None):
    if kind not in ('reviews','gallery'): return jsonify(error='Not found'),404
    fields=['year','quarter','title','studio','rating','character','content'] if kind=='reviews' else ['title','content','photo']
    with db() as c:
        if request.method=='GET': return jsonify(c.execute(f'SELECT * FROM {kind} ORDER BY id').fetchall())
        if request.method=='DELETE':
            n=c.execute(f'DELETE FROM {kind} WHERE id=%s',(id,)).rowcount
            return jsonify(ok=bool(n)),200 if n else 404
        data=request.get_json(silent=True) or {}
        try:
            vals=[str(data.get(f,'')).strip() for f in fields]
            if kind=='reviews':
                if not all(vals): raise ValueError()
                for f,lo,hi in [('year',1900,2100),('quarter',1,4),('rating',1,5)]:
                    if not lo<=int(data[f])<=hi: raise ValueError()
            elif not vals[0] or not vals[2].startswith(('data:image/png;base64,','data:image/jpeg;base64,','data:image/webp;base64,','data:image/gif;base64,')) or len(vals[2])>2800000: raise ValueError()
            if any(len(v)>10000 for f,v in zip(fields,vals) if f!='photo'): raise ValueError()
        except (ValueError,TypeError,KeyError): return jsonify(error='Invalid input'),400
        if request.method=='POST':
            row=c.execute(f'INSERT INTO {kind} ({",".join(fields)}) VALUES ({",".join(["%s"]*len(fields))}) RETURNING id',vals).fetchone()
            return jsonify(row),201
        n=c.execute(f'UPDATE {kind} SET '+','.join(f'{f}=%s' for f in fields)+' WHERE id=%s',vals+[id]).rowcount
        return jsonify(ok=bool(n)),200 if n else 404
