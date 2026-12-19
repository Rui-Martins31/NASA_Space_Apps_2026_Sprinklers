"""Read delta-coded 2-degree MODIS tiles. Each entry is one active cell on one UTC day."""
import base64
import struct
import zlib
from collections import Counter
from datetime import date, datetime, time, timedelta
from functools import lru_cache

from . import DataUnavailable
from .postgres_database import PostgresDatabase
from .. import config
from ..circle_geometry import in_box

EPOCH = date(2000, 11, 1)


class DailyDatabase(PostgresDatabase):
    real_features = config.REAL_DATA_FEATURES | {"cal_02"}

    def __init__(self, url=None):
        self.url = url or config.DATABASE_URL
        rows = self._query("SELECT days FROM modis_days WHERE id=1")
        if not rows:
            raise DataUnavailable("Daily publication incomplete")
        self.days = {date.fromisoformat(d) for d in rows[0]["days"].split(",")}

    def data_range(self):
        return datetime.combine(min(self.days), time.min), datetime.combine(max(self.days), time.max)

    def check_feature(self, feature, query):
        if feature not in self.real_features:
            raise DataUnavailable(config.ERROR_FEATURE_NO_REAL_DATA.format(feature=feature))
        day = query["date_time_from"].date()
        end = query["date_time_to"].date()
        while day <= end:
            if day not in self.days:
                raise DataUnavailable(f"MODIS coverage unavailable on {day} UTC")
            day += timedelta(days=1)

    @lru_cache(maxsize=8)
    def tiles(self, keys):
        placeholders = ",".join(["%s"] * len(keys))
        return self._query(f"SELECT tile,payload,n FROM modis_tiles WHERE tile IN ({placeholders})", keys)

    def observations(self, box, start, end):
        first, last = (start.date()-EPOCH).days, (end.date()-EPOCH).days
        west, east = box["lon_min"], box["lon_max"]
        spans = [(west,east)] if west <= east else [(west,180),(-180,east)]
        keys = []
        for y in range(int((box["lat_min"]+90)//2), min(90,int((box["lat_max"]+90)//2)+1)):
            for left,right in spans:
                for x in range(int((left+180)//2), min(180,int((right+180)//2)+1)):
                    keys.append(y * 180 + x)
        for offset in range(0, len(keys), 48):
            for row in self.tiles(tuple(keys[offset:offset+48])):
                y, x = divmod(row["tile"], 180)
                raw = zlib.decompress(base64.b64decode(row["payload"]))
                if len(raw) != row["n"] * 4:
                    raise DataUnavailable("Incomplete MODIS tile")
                value = 0
                for delta, in struct.iter_unpack("<I", raw):
                    value += delta
                    cell, day = divmod(value,10000)
                    if first <= day <= last:
                        lat = (y*200+cell//200-9000+0.5)/100
                        lon = (x*200+cell%200-18000+0.5)/100
                        if in_box(box,lat,lon):
                            yield lat,lon,EPOCH+timedelta(days=day)

    def daily_counts(self, box, start, end):
        for lat,lon,d in self.observations(box,start,end):
            yield dict(lat=lat,lon=lon,year=d.year,month=d.month,count=1)

    def daily_cells(self, box, start, end):
        counts = Counter((lat,lon) for lat,lon,_ in self.observations(box,start,end))
        return [dict(lat=lat,lon=lon,cell_days=n) for (lat,lon),n in counts.items()]

    def chunk_metrics(self, metric, box, start, end):
        if metric != "cal_02":
            return super().chunk_metrics(metric, box, start, end)
        return (dict(lat=lat,lon=lon,date=d,value=1) for lat,lon,d in self.observations(box,start,end))
