from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import List, Optional
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from datetime import datetime
import uvicorn
import os

DB_CONFIG = {
    'host':     os.getenv('PG_HOST', 'localhost'),
    'database': os.getenv('PG_PLACES_DB', 'moscow_places'),
    'user':     os.getenv('PG_USER', 'uzkel'),
    'password': os.getenv('PG_PASSWORD', 'joker568'),
    'port':     int(os.getenv('PG_PORT', 5432)),
}

class Coordinates(BaseModel):
    lat: float = Field(..., ge=-90, le=90, description="Широта")
    lon: float = Field(..., ge=-180, le=180, description="Долгота")

class AttractionBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    category: str
    description: Optional[str] = None
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    address: str
    rating: Optional[float] = Field(None, ge=0, le=5)
    reviews_count: Optional[int] = Field(0, ge=0)
    working_hours: Optional[str] = None
    entrance_fee: Optional[str] = None
    metro_stations: List[str] = []
    tags: List[str] = []
    image_url: Optional[str] = None

class Attraction(AttractionBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class AttractionWithDistance(Attraction):
    distance: Optional[float] = None

class ResponseMeta(BaseModel):
    code: int
    total: Optional[int] = None
    message: Optional[str] = None

class AttractionListResponse(BaseModel):
    meta: ResponseMeta
    result: Optional[dict] = None

class Database:
    @staticmethod
    @contextmanager
    def get_connection():#проверка на наличие соединения
        conn = psycopg2.connect(**DB_CONFIG)
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def get_all_places(limit: int = 100, offset: int = 0):#Получить все достопримечательности
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM attractions 
                    ORDER BY rating DESC, reviews_count DESC 
                    LIMIT %s OFFSET %s
                    """,
                    (limit, offset)
                )
                items = cur.fetchall()
                cur.execute("SELECT COUNT(*) FROM attractions")
                total = cur.fetchone()['count']
                return {
                    'meta': {'code': 200, 'total': total},
                    'result': {'items': items}
                }
    @staticmethod
    def get_place_by_id(place_id: int):#Получить достопримечательность по ID
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM attractions WHERE id = %s",
                    (place_id,)
                )
                place = cur.fetchone()
                if not place:
                    return None
                return {
                    'meta': {'code': 200},
                    'result': place
                }

    @staticmethod
    def search_by_name(query: str):#Поиск по названию
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM attractions 
                    WHERE name ILIKE %s 
                    ORDER BY rating DESC
                    """,
                    (f'%{query}%',)
                )
                items = cur.fetchall()

                return {
                    'meta': {'code': 200, 'total': len(items)},
                    'result': {'items': items}
                }

    @staticmethod
    def filter_by_category(category: str):#Фильтр по категории
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM attractions 
                    WHERE category ILIKE %s 
                    ORDER BY rating DESC
                    """,
                    (f'%{category}%',)
                )
                items = cur.fetchall()

                return {
                    'meta': {'code': 200, 'total': len(items)},
                    'result': {'items': items}
                }

    @staticmethod
    def search_by_tag(tag: str):
        #Поиск по тегу
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM attractions 
                    WHERE %s = ANY(tags) 
                    ORDER BY rating DESC
                    """,
                    (tag,)
                )
                items = cur.fetchall()

                return {
                    'meta': {'code': 200, 'total': len(items)},
                    'result': {'items': items}
                }

    @staticmethod
    def find_nearby(lat: float, lon: float, radius_km: float = 5.0):
        #Найти ближайшие места
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT *, 
                      (6371 * acos(
                        cos(radians(%s)) * cos(radians(lat)) * 
                        cos(radians(lon) - radians(%s)) + 
                        sin(radians(%s)) * sin(radians(lat))
                      )) AS distance
                    FROM attractions
                    WHERE (6371 * acos(
                      cos(radians(%s)) * cos(radians(lat)) * 
                      cos(radians(lon) - radians(%s)) + 
                      sin(radians(%s)) * sin(radians(lat))
                    )) <= %s
                    ORDER BY distance
                    """,
                    (lat, lon, lat, lat, lon, lat, radius_km)
                )
                items = cur.fetchall()
                # Округление расстояния
                for item in items:
                    if item.get('distance'):
                        item['distance'] = round(item['distance'], 2)

                return {
                    'meta': {'code': 200, 'total': len(items), 'radius': f'{radius_km} км'},
                    'result': {'items': items}
                }

    @staticmethod
    def filter_by_metro(station: str):
        #Фильтр по станции метро
        with Database.get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM attractions 
                    WHERE EXISTS (
                        SELECT 1 FROM unnest(metro_stations) AS s 
                        WHERE s ILIKE %s
                    )
                    ORDER BY rating DESC
                    """,
                    (f'%{station}%',)
                )
                items = cur.fetchall()
                return {
                    'meta': {'code': 200, 'total': len(items)},
                    'result': {'items': items}
                }

app = FastAPI(
    title="Moscow Places API",
    description="API для туристических достопримечательностей Москвы",
    version="1.0.0"
)
# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    #Главная страница
    return {
        "message": "Moscow Places API",
        "version": "1.0.0",
        "endpoints": {
            "GET /api/places":                  "Получить все места",
            "GET /api/places/{id}":             "Получить место по ID",
            "GET /api/places/search/name":      "Поиск по названию",
            "GET /api/places/search/nearby":    "Найти ближайшие места",
            "GET /api/places/search/category":  "Фильтр по категории",
            "GET /api/places/search/tag":       "Поиск по тегу",
            "GET /api/places/search/metro":     "Фильтр по станции метро",
        }
    }


@app.get("/api/places", response_model=AttractionListResponse)
async def get_all_places(
        limit: int = Query(100, ge=1, le=1000, description="Количество результатов"),
        offset: int = Query(0, ge=0, description="Смещение для пагинации")
):
    #Получить все достопримечательности
    try:
        return Database.get_all_places(limit, offset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/places/{place_id}")
async def get_place(place_id: int):
    #Получить достопримечательность по ID
    try:
        result = Database.get_place_by_id(place_id)
        if not result:
            raise HTTPException(status_code=404, detail="Place not found")
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/places/search/name")
async def search_by_name(q: str = Query(..., min_length=1, description="Поисковый запрос")):
    #Поиск по названию
    try:
        return Database.search_by_name(q)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
@app.get("/api/places/search/nearby")
async def find_nearby(
        lat: float = Query(..., ge=-90, le=90, description="Широта"),
        lon: float = Query(..., ge=-180, le=180, description="Долгота"),
        radius: float = Query(5.0, gt=0, le=50, description="Радиус поиска в км")
):
    #Найти ближайшие места
    try:
        return Database.find_nearby(lat, lon, radius)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/places/search/category")
async def filter_by_category(
    category: str = Query(..., min_length=1, description="Категория")
):
    try:
        return Database.filter_by_category(category)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/places/search/tag")
async def search_by_tag(
    tag: str = Query(..., min_length=1, description="Тег")
):
    try:
        return Database.search_by_tag(tag)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/places/search/metro")
async def filter_by_metro(
    station: str = Query(..., min_length=1, description="Название станции метро")
):
    try:
        return Database.filter_by_metro(station)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    try:
        with Database.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM attractions")
                count = cur.fetchone()[0]
        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "database": {"status": "healthy", "attractions": count}
        }
    except Exception as e:
        return JSONResponse(status_code=503, content={
            "status": "unhealthy",
            "timestamp": datetime.now().isoformat(),
            "database": {"status": "unhealthy", "error": str(e)}
        })
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8002, reload=True)