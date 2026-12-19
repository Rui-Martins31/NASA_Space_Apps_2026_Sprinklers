from pathlib import Path
import base64, zlib, os, duckdb, psycopg
import numpy as np

def run():
    db = duckdb.connect()
    db.execute("SET threads=4")
    db.execute("SET memory_limit='3GB'")
    source_sql = """SELECT (ilat::INT//200)*180+ilon::INT//200 tile,
        ((ilat::INT%200*200+ilon::INT%200)*10000 + (date::DATE-DATE '2000-11-01'))::INTEGER v
        FROM 'data/metrics/l1_cal_daily/**/*.parquet' WHERE in_modis"""
    coverage = db.execute("""SELECT date::DATE FROM 'data/metrics/l1_cal_coverage/**/*.parquet'
        WHERE instrument='MODIS' AND n_rows_global>0 ORDER BY date""").fetchall()
    assert len(coverage)==9166
    with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True) as con:
        con.execute("CREATE TABLE IF NOT EXISTS modis_tiles (tile INTEGER PRIMARY KEY, payload TEXT NOT NULL, n INTEGER NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS modis_days (id INTEGER PRIMARY KEY, days TEXT NOT NULL)")
        done=dict(con.execute("SELECT tile,n FROM modis_tiles").fetchall())
        total=0
        batch=bytearray()
        def flush():
            with con.cursor() as cur, cur.copy("COPY modis_tiles (tile,payload,n) FROM STDIN WITH (FORMAT csv)") as cp:
                cp.write(bytes(batch))
            batch.clear()
            print(total,flush=True)
        for band in range(0,90,5):
            # One ten-degree source partition per band.
            path=Path(f'data/metrics/l1_cal_daily/lat_band={band//5}')
            if not path.exists(): continue
            db.execute("CREATE OR REPLACE VIEW part AS " + source_sql.replace('l1_cal_daily/**',f'l1_cal_daily/lat_band={band//5}/**'))
            a=db.execute("SELECT tile,v FROM part ORDER BY tile,v").fetchnumpy()
            keys,starts=np.unique(a['tile'],return_index=True)
            for k,start,end in zip(keys,starts,[*starts[1:],len(a['v'])]):
                vals=a['v'][start:end]
                assert np.all(vals[1:]>vals[:-1])
                total+=len(vals)
                if int(k) in done:
                    assert done[int(k)]==len(vals)
                    continue
                payload=base64.b64encode(zlib.compress(np.diff(vals,prepend=0).astype('<u4').tobytes(),1))
                batch.extend(str(k).encode()+b','+payload+b','+str(len(vals)).encode()+b'\n')
                if len(batch)>3000000: flush()
        if batch: flush()
        assert total==95106019==con.execute('SELECT sum(n) FROM modis_tiles').fetchone()[0]
        con.execute("INSERT INTO modis_days VALUES (1,%s)",(','.join(str(d) for d, in coverage),))
        print('Published',total,flush=True)
if __name__=='__main__': run()
