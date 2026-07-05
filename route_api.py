from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from contextlib import contextmanager
from contextlib import asynccontextmanager
import uvicorn
import math
import heapq
import sqlite3
import psycopg2
import json
import os
# Модели данных
class LocationData(BaseModel):
    #Модель для получения GPS координат от Android
    latitude: float = Field(..., description="Широта")
    longitude: float = Field(..., alias="longitude", description="Долгота")
    accuracy: float = Field(..., description="Точность в метрах")
    altitude: Optional[float] = Field(None, description="Высота над уровнем моря")
    speed: Optional[float] = Field(None, description="Скорость в м/с")
    timestamp: str = Field(..., description="Время получения координат")

    class Config:
        populate_by_name = True  # Позволяет использовать как longitude, так и lon
class LocationResponse(BaseModel):
    #Ответ после сохранения локации
    status: str
    message: str
    saved_location: LocationData

class LocationHistoryResponse(BaseModel):
    #История перемещений пользователя
    count: int
    locations: List[Dict]

class Coordinate(BaseModel):
    lat: float = Field(..., description="Широта")
    lon: float = Field(..., description="Долгота")


class Node(BaseModel):
    id: int
    lat: float
    lon: float
    name: Optional[str] = None
    node_type: str = Field(default="intersection", description="crosswalk, intersection, poi")


class Edge(BaseModel):
    from_node: int
    to_node: int
    distance: float
    walk_time: float
    road_type: str = Field(default="sidewalk", description="sidewalk, crosswalk, path")


class RouteRequest(BaseModel):
    start: Coordinate
    end: Coordinate
    routing_type: str = Field(default="fastest", description="fastest, shortest, pedestrian")

class RouteStep(BaseModel):
    instruction: str
    distance: float
    duration: float
    start_location: Coordinate
    end_location: Coordinate
    maneuver: str

class RouteResponse(BaseModel):
    status: str
    distance: float
    duration: float
    steps: List[RouteStep]
    coordinates: List[Coordinate]
    summary: str

# База данных

@contextmanager
def get_db():
    conn = sqlite3.connect('navigation.db', check_same_thread=False)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_database():
    with get_db() as conn:
        cursor = conn.cursor()

        # Существующие таблицы (nodes, edges) - оставьте как есть
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                name TEXT,
                node_type TEXT DEFAULT 'intersection',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_nodes_lat ON nodes(lat)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_nodes_lon ON nodes(lon)
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_node INTEGER NOT NULL,
                to_node INTEGER NOT NULL,
                distance REAL NOT NULL,
                walk_time REAL NOT NULL,
                road_type TEXT DEFAULT 'sidewalk',
                is_bidirectional BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (from_node) REFERENCES nodes(id),
                FOREIGN KEY (to_node) REFERENCES nodes(id)
            )
        ''')

        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_edges_from ON edges(from_node)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_edges_to ON edges(to_node)
        ''')

        #ТАБЛИЦА ДЛЯ ХРАНЕНИЯ GPS КООРДИНАТ
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_locations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                accuracy REAL,
                altitude REAL,
                speed REAL,
                timestamp TEXT NOT NULL,
                received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Индексы для быстрого поиска
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_locations_timestamp 
            ON user_locations(timestamp)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_locations_received 
            ON user_locations(received_at)
        ''')

        conn.commit()


# Утилиты

def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    #Вычисление расстояния между двумя точками (формула гаверсинусов)
    R = 6371000  # Радиус Земли в метрах
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def find_nearest_node(lat: float, lon: float) -> Optional[int]:
    #Поиск ближайшего узла к заданным координатам
    delta = 0.01
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, lat, lon FROM nodes WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?',
            (lat - delta, lat + delta, lon - delta, lon + delta)
        )
        nodes = cursor.fetchall()
        if not nodes:
            # fallback — полный скан
            cursor.execute('SELECT id, lat, lon FROM nodes')
            nodes = cursor.fetchall()
        min_distance = float('inf')
        nearest_node_id = None

        for node in nodes:
            distance = haversine_distance(lat, lon, node['lat'], node['lon'])
            if distance < min_distance:
                min_distance = distance
                nearest_node_id = node['id']

        return nearest_node_id


def build_graph() -> Dict[int, List[Tuple[int, float, float]]]:
    #Построение графа из базы данных
    graph = {}

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT from_node, to_node, distance, walk_time, is_bidirectional FROM edges')
        edges = cursor.fetchall()

        if not edges:
            return graph  # Пустой граф, если нет ребер
        for edge in edges:
            from_node = edge['from_node']
            to_node = edge['to_node']
            distance = edge['distance']
            walk_time = edge['walk_time']
            is_bidirectional = edge.get('is_bidirectional', 1)

            # Добавляем прямое ребро
            if from_node not in graph:
                graph[from_node] = []
            graph[from_node].append((to_node, distance, walk_time))

            # Если двустороннее, добавляем обратное ребро
            if is_bidirectional:
                if to_node not in graph:
                    graph[to_node] = []
                graph[to_node].append((from_node, distance, walk_time))

    return graph


def dijkstra(graph: Dict[int, List[Tuple[int, float, float]]],start: int,end: int,routing_type: str = "fastest") -> Tuple[List[int], float]:
    # Выбираем метрику оптимизации
    metric_index = 1 if routing_type == "fastest" else 0  # 0: distance, 1: walk_time
    # Инициализация
    # Фикс — явно добавить start/end в словари
    distances = {node: float('inf') for node in graph}
    distances.setdefault(start, float('inf'))
    distances.setdefault(end, float('inf'))
    distances[start] = 0
    previous = {node: None for node in graph}
    previous.setdefault(start, None)
    previous.setdefault(end, None)
    priority_queue = [(0, start)]
    visited = set()

    while priority_queue:
        current_distance, current_node = heapq.heappop(priority_queue)
        if current_node in visited:
            continue
        visited.add(current_node)
        if current_node == end:
            break
        if current_node not in graph:
            continue
        for neighbor, distance, walk_time in graph[current_node]:
            metric_value = walk_time if metric_index == 1 else distance
            new_distance = current_distance + metric_value
            if new_distance < distances[neighbor]:
                distances[neighbor] = new_distance
                previous[neighbor] = current_node
                heapq.heappush(priority_queue, (new_distance, neighbor))
    # Восстановление пути
    path = []
    current = end
    if end not in previous or (previous[end] is None and end != start):
        return [], float('inf')
    while current is not None:
        path.append(current)
        current = previous[current]
    path.reverse()
    return path, distances.get(end, float('inf'))

# Перевод типов дорог OSM на русский
HIGHWAY_RU = {
    "footway":       "пешеходной дорожке",
    "pedestrian":    "пешеходной зоне",
    "path":          "тропе",
    "cycleway":      "велодорожке",
    "residential":   "жилой улице",
    "living_street": "придомовой территории",
    "primary":       "главной дороге",
    "secondary":     "дороге",
    "tertiary":      "дороге",
    "trunk":         "трассе",
    "service":       "проезду",
    "track":         "грунтовой дороге",
    "steps":         "лестнице",
}

WALK_SPEED_MS = 1.4   # м/с — для routing_type="pedestrian"
CAR_SPEED_MS = 14.0   # м/с — для "fastest" / "shortest"


def get_route_steps(route_rows: list, routing_type: str = "fastest") -> List[RouteStep]:
    """
    Строит пошаговые инструкции из результата pgr_dijkstra + JOIN ways/ways_vertices_pgr.

    route_rows — список словарей с полями:
        seq, node, edge, agg_cost, lat, lon, highway, name, length_m
    Каждая строка описывает вершину пути и ребро, ведущее К СЛЕДУЮЩЕЙ вершине.
    Последняя строка (edge == -1) — конечная точка, без исходящего ребра.
    """
    if len(route_rows) < 2:
        return []

    speed_ms = WALK_SPEED_MS if routing_type == "pedestrian" else CAR_SPEED_MS

    steps = []
    for i in range(len(route_rows) - 1):
        current = route_rows[i]
        nxt     = route_rows[i + 1]

        # edge == -1 означает "нет исходящего ребра" (конечная вершина) — пропускаем
        if current["edge"] == -1 or current["lat"] is None or nxt["lat"] is None:
            continue

        direction = get_direction(
            current["lat"], current["lon"],
            nxt["lat"],     nxt["lon"]
        )

        road_type_ru = HIGHWAY_RU.get(current["highway"], "дороге")

        instruction = f"Двигайтесь на {direction} по {road_type_ru}"
        if current["name"]:
            instruction += f" ({current['name']})"

        distance = current["length_m"] or 0.0
        duration = distance / speed_ms

        steps.append(RouteStep(
            instruction=instruction,
            distance=distance,
            duration=duration,
            start_location=Coordinate(lat=current["lat"], lon=current["lon"]),
            end_location=Coordinate(lat=nxt["lat"], lon=nxt["lon"]),
            maneuver="straight"
        ))

    return steps
def get_direction(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    delta_lon = math.radians(lon2 - lon1)
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    y = math.sin(delta_lon) * math.cos(lat2_rad)
    x = math.cos(lat1_rad) * math.sin(lat2_rad) - math.sin(lat1_rad) * math.cos(lat2_rad) * math.cos(delta_lon)
    angle = (math.degrees(math.atan2(y, x)) + 360) % 360
    if angle < 22.5 or angle >= 337.5:
        return "север"
    elif angle < 67.5:
        return "северо-восток"
    elif angle < 112.5:
        return "восток"
    elif angle < 157.5:
        return "юго-восток"
    elif angle < 202.5:
        return "юг"
    elif angle < 247.5:
        return "юго-запад"
    elif angle < 292.5:
        return "запад"
    else:
        return "северо-запад"

# API Эндпоинты
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield
app = FastAPI(
    lifespan=lifespan,
    title="Navigation API",
    description="Пешеходная навигация на основе алгоритма Дейкстры",
    version="1.0.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
@app.get("/", tags=["General"])
async def root():
    return {
        "message": "Navigation API v1.0",
        "endpoints": {
            "location": "/location",
            "location_history": "/location/history",
            "location_latest": "/location/latest",
            "route": "/api/v1/route",
            "route_from_current": "/api/v1/route/from-current",
            "nodes": "/api/v1/nodes",
            "nearest": "/api/v1/nearest"
        }
    }


@app.post("/location", response_model=LocationResponse, status_code=201, tags=["Location Tracking"])
async def save_location(location: LocationData):
    #Сохранение GPS координат от Android приложения
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Сохраняем координаты в базу данных
            cursor.execute('''
                INSERT INTO user_locations 
                (latitude, longitude, accuracy, altitude, speed, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                location.latitude,
                location.longitude,
                location.accuracy,
                location.altitude,
                location.speed,
                location.timestamp
            ))

            conn.commit()
            location_id = cursor.lastrowid

            return LocationResponse(
                status="success",
                message=f"Координаты успешно сохранены (ID: {location_id})",
                saved_location=location
            )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка сохранения координат: {str(e)}"
        )


@app.get("/location/history", response_model=LocationHistoryResponse, tags=["Location Tracking"])
async def get_location_history(
        limit: int = Query(100, ge=1, le=1000, description="Количество записей"),
        offset: int = Query(0, ge=0, description="Смещение для пагинации")
):
    #Возвращает список сохраненных GPS координат с возможностью пагинации
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Подсчет общего количества записей
            cursor.execute('SELECT COUNT(*) as total FROM user_locations')
            total = cursor.fetchone()['total']

            # Получение записей с пагинацией
            cursor.execute('''
                SELECT 
                    id, 
                    latitude, 
                    longitude, 
                    accuracy, 
                    altitude, 
                    speed, 
                    timestamp,
                    received_at
                FROM user_locations
                ORDER BY received_at DESC
                LIMIT ? OFFSET ?
            ''', (limit, offset))
            locations = cursor.fetchall()
            return LocationHistoryResponse(
                count=total,
                locations=[dict(loc) for loc in locations]
            )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка получения истории: {str(e)}"
        )


@app.get("/location/latest", tags=["Location Tracking"])
async def get_latest_location():
    #Получить последнюю известную позицию пользователя
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            cursor.execute('''
                SELECT 
                    id, 
                    latitude, 
                    longitude, 
                    accuracy, 
                    altitude, 
                    speed, 
                    timestamp,
                    received_at
                FROM user_locations
                ORDER BY received_at DESC
                LIMIT 1
            ''')

            location = cursor.fetchone()

            if not location:
                raise HTTPException(
                    status_code=404,
                    detail="История локаций пуста"
                )

            return dict(location)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка получения локации: {str(e)}"
        )


@app.delete("/location/history", tags=["Location Tracking"])
async def clear_location_history():
    #Очистить всю историю перемещений
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            cursor.execute('SELECT COUNT(*) as total FROM user_locations')
            deleted_count = cursor.fetchone()['total']

            cursor.execute('DELETE FROM user_locations')
            conn.commit()

            return {
                "status": "success",
                "message": f"Удалено {deleted_count} записей",
                "deleted_count": deleted_count
            }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка удаления истории: {str(e)}"
        )


@app.get("/location/stats", tags=["Location Tracking"])
async def get_location_stats():
    """
    Получить статистику по сохраненным локациям

    Возвращает информацию о количестве точек, временном диапазоне и т.д.
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            cursor.execute('''
                SELECT 
                    COUNT(*) as total_locations,
                    MIN(received_at) as first_location,
                    MAX(received_at) as last_location,
                    AVG(accuracy) as avg_accuracy,
                    AVG(speed) as avg_speed
                FROM user_locations
            ''')

            stats = cursor.fetchone()

            return {
                "total_locations": stats['total_locations'],
                "first_location": stats['first_location'],
                "last_location": stats['last_location'],
                "average_accuracy_meters": round(stats['avg_accuracy'], 2) if stats['avg_accuracy'] else None,
                "average_speed_ms": round(stats['avg_speed'], 2) if stats['avg_speed'] else None
            }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка получения статистики: {str(e)}")

DB_CONFIG = {
    'dbname':   os.getenv('PG_DBNAME', 'gis'),
    'user':     os.getenv('PG_USER', 'uzkel'),
    'host':     os.getenv('PG_HOST', 'localhost'),
    'port':     int(os.getenv('PG_PORT', 5432)),
    'password': os.getenv('PG_PASSWORD', 'joker568'),
}

def get_pg_connection():
    return psycopg2.connect(**DB_CONFIG)


@app.post("/api/v1/route", response_model=RouteResponse, tags=["Routing"])
async def calculate_route(request: RouteRequest):
    conn = None
    try:
        conn = get_pg_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT id FROM ways_vertices_pgr
            WHERE in_main_component
            ORDER BY the_geom <-> ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 3857)
            LIMIT 1
        """, (request.start.lon, request.start.lat))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Не удалось найти ближайший узел к начальной точке")
        start_node_id = row[0]

        cur.execute("""
            SELECT id FROM ways_vertices_pgr
            WHERE in_main_component
            ORDER BY the_geom <-> ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 3857)
            LIMIT 1
        """, (request.end.lon, request.end.lat))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Не удалось найти ближайший узел к конечной точке")
        end_node_id = row[0]

        cur.execute("""
            SELECT
                route.seq, route.node, route.edge, route.agg_cost,
                ST_X(ST_Transform(v.the_geom, 4326)) as lon,
                ST_Y(ST_Transform(v.the_geom, 4326)) as lat,
                w.highway, w.name, w.length_m
            FROM pgr_dijkstra(
                'SELECT id, source, target, length_m as cost FROM ways',
                %s, %s, directed := false
            ) AS route
            LEFT JOIN ways_vertices_pgr v ON route.node = v.id
            LEFT JOIN ways w ON route.edge = w.id
            ORDER BY route.seq
        """, (start_node_id, end_node_id))

        columns = ["seq", "node", "edge", "agg_cost", "lon", "lat", "highway", "name", "length_m"]
        rows = [dict(zip(columns, r)) for r in cur.fetchall()]

        if not rows:
            raise HTTPException(status_code=404, detail="Маршрут не найден")

        total_distance = rows[-1]["agg_cost"]
        speed_ms = {"fastest": 14.0, "shortest": 14.0, "pedestrian": 1.4}.get(request.routing_type, 14.0)
        total_duration = total_distance / speed_ms

        coordinates = [Coordinate(lat=r["lat"], lon=r["lon"]) for r in rows]

        return RouteResponse(
            status="success",
            distance=total_distance,
            duration=total_duration,
            steps=get_route_steps(rows, request.routing_type),
            coordinates=coordinates,
            summary=f"Маршрут: {total_distance:.0f} м, примерно {int(total_duration / 60)} мин"
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if conn is not None:
            conn.close()

@app.post("/api/v1/route/from-current", response_model=RouteResponse, tags=["Routing"])
async def calculate_route_from_current(
        end: Coordinate,
        routing_type: str = Query("fastest", description="fastest или shortest")
):
    #Построить маршрут от текущей позиции пользователя до указанной точки
    try:
        # Получаем последнюю локацию пользователя
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT latitude, longitude
                FROM user_locations
                ORDER BY received_at DESC
                LIMIT 1
            ''')

            last_location = cursor.fetchone()

            if not last_location:
                raise HTTPException(
                    status_code=404,
                    detail="Нет сохраненных координат. Сначала отправьте текущую локацию."
                )

            # Создаем запрос маршрута
            start = Coordinate(
                lat=last_location['latitude'],
                lon=last_location['longitude']
            )

            route_request = RouteRequest(
                start=start,
                end=end,
                routing_type=routing_type
            )

            # Используем существующую функцию расчета маршрута
            return await calculate_route(route_request)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка построения маршрута: {str(e)}"
        )

@app.get("/api/v1/nodes", tags=["Data"])
async def get_nodes():
    """Получить все узлы из базы данных"""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id, lat, lon, name, node_type FROM nodes')
        nodes = cursor.fetchall()

        return {
            "count": len(nodes),
            "nodes": [dict(node) for node in nodes]
        }

@app.get("/api/v1/nearest", tags=["Data"])
async def get_nearest_node_endpoint(lat: float = Query(..., description="Широта"),lon: float = Query(..., description="Долгота")):
    node_id = find_nearest_node(lat, lon)
    if not node_id:
        raise HTTPException(status_code=404, detail="Узлы не найдены")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id, lat, lon, name, node_type FROM nodes WHERE id = ?', (node_id,))
        node = cursor.fetchone()
        if node:
            return dict(node)
        else:
            raise HTTPException(status_code=404, detail="Узел не найден")


@app.get("/api/v1/health", tags=["General"])
async def health_check():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) as node_count FROM nodes')
        node_count = cursor.fetchone()['node_count']
        cursor.execute('SELECT COUNT(*) as edge_count FROM edges')
        edge_count = cursor.fetchone()['edge_count']

    pg_status = "unavailable"
    ways_count = 0
    try:
        pg_conn = get_pg_connection()
        pg_cur = pg_conn.cursor()
        pg_cur.execute("SELECT COUNT(*) FROM ways")
        ways_count = pg_cur.fetchone()[0]
        pg_status = "healthy"
        pg_conn.close()
    except Exception:
        pass

    body = {
        "status": "healthy" if pg_status == "healthy" else "degraded",
        "timestamp": datetime.now().isoformat(),
        "database": {"nodes": node_count, "edges": edge_count},
        "routing_graph": {"status": pg_status, "ways": ways_count}
    }
    status_code = 200 if pg_status == "healthy" else 503
    return JSONResponse(status_code=status_code, content=body)
# API для управления данными
class NodeCreate(BaseModel):
    lat: float = Field(..., ge=-90, le=90, description="Широта")
    lon: float = Field(..., ge=-180, le=180, description="Долгота")
    name: Optional[str] = None
    node_type: str = Field(default="intersection", description="crosswalk, intersection, poi")

class EdgeCreate(BaseModel):
    from_node: int = Field(..., gt=0)
    to_node: int = Field(..., gt=0)
    distance: Optional[float] = Field(None, description="Расстояние в метрах (рассчитается автоматически)")
    walk_time: Optional[float] = Field(None, description="Время в секундах (рассчитается автоматически)")
    road_type: str = Field(default="sidewalk", description="sidewalk, crosswalk, path")
    is_bidirectional: bool = Field(default=True, description="Двустороннее ли движение")

class BulkNodesCreate(BaseModel):
    nodes: List[NodeCreate]

class BulkEdgesCreate(BaseModel):
    edges: List[EdgeCreate]

@app.post("/api/v1/nodes", tags=["Data Management"], status_code=201)
async def create_node(node: NodeCreate):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO nodes (lat, lon, name, node_type) VALUES (?, ?, ?, ?)',(node.lat, node.lon, node.name, node.node_type)
        )
        conn.commit()
        node_id = cursor.lastrowid
        return {
            "id": node_id,
            "lat": node.lat,
            "lon": node.lon,
            "name": node.name,
            "node_type": node.node_type,
            "message": "Узел успешно создан"
        }

@app.post("/api/v1/nodes/bulk", tags=["Data Management"], status_code=201)
async def create_nodes_bulk(data: BulkNodesCreate):
    with get_db() as conn:
        cursor = conn.cursor()
        nodes_data = [(n.lat, n.lon, n.name, n.node_type) for n in data.nodes]
        cursor.executemany(
            'INSERT INTO nodes (lat, lon, name, node_type) VALUES (?, ?, ?, ?)',
            nodes_data
        )
        conn.commit()
        return {
            "created": len(data.nodes),
            "message": f"Успешно создано {len(data.nodes)} узлов"
        }

@app.post("/api/v1/edges", tags=["Data Management"], status_code=201)
async def create_edge(edge: EdgeCreate):
    with get_db() as conn:
        cursor = conn.cursor()
        # Проверяем существование узлов
        cursor.execute('SELECT lat, lon FROM nodes WHERE id = ?', (edge.from_node,))
        from_node_data = cursor.fetchone()
        cursor.execute('SELECT lat, lon FROM nodes WHERE id = ?', (edge.to_node,))
        to_node_data = cursor.fetchone()
        if not from_node_data or not to_node_data:
            raise HTTPException(status_code=404, detail="Один или оба узла не найдены")
        # Вычисляем расстояние и время, если не указаны
        distance = edge.distance
        if distance is None:
            distance = haversine_distance(
                from_node_data['lat'], from_node_data['lon'],
                to_node_data['lat'], to_node_data['lon']
            )
        walk_time = edge.walk_time
        if walk_time is None:
            # Средняя скорость пешехода: 5 км/ч = 1.39 м/с
            walk_time = distance / 1.39
        cursor.execute(
            '''INSERT INTO edges (from_node, to_node, distance, walk_time, road_type, is_bidirectional) 
               VALUES (?, ?, ?, ?, ?, ?)''',
            (edge.from_node, edge.to_node, distance, walk_time, edge.road_type, edge.is_bidirectional)
        )
        conn.commit()
        edge_id = cursor.lastrowid

        return {
            "id": edge_id,
            "from_node": edge.from_node,
            "to_node": edge.to_node,
            "distance": distance,
            "walk_time": walk_time,
            "road_type": edge.road_type,
            "is_bidirectional": edge.is_bidirectional,
            "message": "Ребро успешно создано"
        }
@app.post("/api/v1/edges/bulk", tags=["Data Management"], status_code=201)
async def create_edges_bulk(data: BulkEdgesCreate):
    with get_db() as conn:
        cursor = conn.cursor()
        edges_data = []
        for edge in data.edges:
            # Получаем координаты узлов для расчёта
            cursor.execute('SELECT lat, lon FROM nodes WHERE id = ?', (edge.from_node,))
            from_node_data = cursor.fetchone()
            cursor.execute('SELECT lat, lon FROM nodes WHERE id = ?', (edge.to_node,))
            to_node_data = cursor.fetchone()
            if not from_node_data or not to_node_data:
                continue  # Пропускаем несуществующие узлы
            distance = edge.distance
            if distance is None:
                distance = haversine_distance(
                    from_node_data['lat'], from_node_data['lon'],
                    to_node_data['lat'], to_node_data['lon']
                )

            walk_time = edge.walk_time
            if walk_time is None:
                walk_time = distance / 1.39  # 5 км/ч
            edges_data.append((
                edge.from_node, edge.to_node, distance, walk_time,
                edge.road_type, edge.is_bidirectional
            ))

        if edges_data:
            cursor.executemany(
                '''INSERT INTO edges (from_node, to_node, distance, walk_time, road_type, is_bidirectional) 
                   VALUES (?, ?, ?, ?, ?, ?)''',
                edges_data
            )
            conn.commit()

        return {
            "created": len(edges_data),
            "message": f"Успешно создано {len(edges_data)} рёбер"
        }
@app.delete("/api/v1/nodes/{node_id}", tags=["Data Management"])
async def delete_node(node_id: int):
    with get_db() as conn:
        cursor = conn.cursor()
        # Проверяем существование узла
        cursor.execute('SELECT id FROM nodes WHERE id = ?', (node_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Узел не найден")
        # Удаляем связанные рёбра
        cursor.execute('DELETE FROM edges WHERE from_node = ? OR to_node = ?', (node_id, node_id))
        # Удаляем узел
        cursor.execute('DELETE FROM nodes WHERE id = ?', (node_id,))
        conn.commit()
        return {"message": f"Узел {node_id} и связанные рёбра успешно удалены"}

@app.delete("/api/v1/edges/{edge_id}", tags=["Data Management"])
async def delete_edge(edge_id: int):
    """Удалить ребро из базы данных"""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM edges WHERE id = ?', (edge_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Ребро не найдено")
        cursor.execute('DELETE FROM edges WHERE id = ?', (edge_id,))
        conn.commit()
        return {"message": f"Ребро {edge_id} успешно удалено"}

@app.get("/api/v1/edges", tags=["Data"])
async def get_edges(
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0)
):
    #Получить список рёбер с пагинациейS
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) as total FROM edges')
        total = cursor.fetchone()['total']
        cursor.execute(
            '''SELECT e.id, e.from_node, e.to_node, e.distance, e.walk_time, 
                      e.road_type, e.is_bidirectional,
                      n1.name as from_name, n2.name as to_name
               FROM edges e
               LEFT JOIN nodes n1 ON e.from_node = n1.id
               LEFT JOIN nodes n2 ON e.to_node = n2.id
               LIMIT ? OFFSET ?''',
            (limit, offset)
        )
        edges = cursor.fetchall()
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "edges": [dict(edge) for edge in edges]
        }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)