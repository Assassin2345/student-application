import math
import threading
from kivy_garden.mapview import MapView, MapMarker, MapLayer
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.graphics import Color, RoundedRectangle, Line, Rectangle, Ellipse
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.popup import Popup
from kivy.clock import Clock
from kivy.utils import platform
from gateway_client import GatewayClient

GATEWAY_FOR_GPS = "http://192.168.0.101:8080"

def start_gps_service():
    if platform != "android":
        return
    try:
        from jnius import autoclass
        LocationService = autoclass("org.example.LocationService")
        LocationService.GATEWAY_URL = GATEWAY_FOR_GPS
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Intent = autoclass("android.content.Intent")
        Build = autoclass("android.os.Build$VERSION")
        activity = PythonActivity.mActivity
        intent = Intent(activity, LocationService)
        intent.putExtra("tracking_mode", 0)
        if Build.SDK_INT >= 26:
            activity.startForegroundService(intent)
        else:
            activity.startService(intent)
        print("GPS service: запущен")
    except Exception as e:
        print(f"GPS service: ошибка — {e}")

def get_current_position():
    try:
        import requests
        r = requests.get(GATEWAY_FOR_GPS + "/location/latest", timeout=2)
        if r.status_code == 200:
            d = r.json()
            return (d["latitude"], d["longitude"], d.get("accuracy", 100.0))
    except Exception as e:
        print(f"GPS read error: {e}")
    return None

LAN_GATEWAY_URL     = "http://192.168.1.100:8080"
DESKTOP_GATEWAY_URL = "http://localhost:8080"

def resolve_gateway_url() -> str:
    return "http://192.168.0.101:8080"

class SearchBar(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.size = (300, 40)
        self.padding = [6, 4]
        self.orientation = "horizontal"
        with self.canvas.before:
            Color(0.75, 0.75, 0.75, 1)
            self.border = RoundedRectangle(pos=self.pos, size=self.size, radius=[12])
            Color(1, 1, 1, 1)
            self.bg = RoundedRectangle(
                pos=(self.x + 2, self.y + 2),
                size=(self.width - 4, self.height - 4),
                radius=[10]
            )
        self.bind(pos=self._update, size=self._update)
        self.search_input = TextInput(
            hint_text="Поиск мест...",
            multiline=False,
            size_hint_x=1,
            background_normal="", background_active="",
            background_color=(0, 0, 0, 0),
            foreground_color=(0, 0, 0, 1),
            cursor_color=(0, 0, 0, 1),
            padding=[10, 6, 10, 6],
            font_size="14sp"
        )
        self.add_widget(self.search_input)

    def _update(self, *_):
        self.border.pos  = self.pos
        self.border.size = self.size
        self.bg.pos  = (self.x + 2, self.y + 2)
        self.bg.size = (self.width - 4, self.height - 4)


class WhiteBar(AnchorLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint_y = None
        self.height = 160
        with self.canvas.before:
            Color(0.97, 0.97, 0.97, 1)
            self.bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._update_bg, size=self._update_bg)

        center = AnchorLayout(anchor_x="center", anchor_y="center")
        container = BoxLayout(
            orientation="horizontal", spacing=90,
            size_hint=(None, None), size=(360, 110)
        )

        def make_circle_btn(image):
            outer = AnchorLayout(
                anchor_x="center", anchor_y="center",
                size_hint=(None, None), size=(120, 120)
            )
            with outer.canvas.before:
                Color(1, 1, 1, 1)
                outer._circle = Ellipse(pos=outer.pos, size=outer.size)
                Color(0.82, 0.82, 0.82, 1)
                outer._border = Line(ellipse=(outer.x, outer.y, outer.width, outer.height), width=1.2)
            def upd(o, v):
                o._circle.pos = o.pos
                o._circle.size = o.size
                o._border.ellipse = (o.x, o.y, o.width, o.height)
            outer.bind(pos=upd, size=upd)
            btn = Button(
                background_normal=image, background_down=image,
                size_hint=(None, None), size=(84, 84),
                border=(0, 0, 0, 0), background_color=(1, 1, 1, 1)
            )
            outer.add_widget(btn)
            return outer, btn

        navi_outer, self.btn_navi = make_circle_btn("navi.png")
        best_outer, self.btn_best = make_circle_btn("bests.png")
        container.add_widget(navi_outer)
        container.add_widget(best_outer)
        center.add_widget(container)
        self.add_widget(center)

    def _update_bg(self, *_):
        self.bg.pos  = self.pos
        self.bg.size = self.size


class RoundedButton(Button):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.after:
            Color(0, 0, 0, 1)
            self.border_line = Line(
                rounded_rectangle=(self.x, self.y, self.width, self.height, 10),
                width=0.5
            )
        self.bind(pos=self._update, size=self._update)

    def _update(self, *_):
        self.border_line.rounded_rectangle = (
            self.x, self.y, self.width, self.height, 10
        )


class MyMapView(MapView):
    """Карта с поддержкой выбора точек маршрута двойным тапом."""

    def on_touch_down(self, touch):
        app = App.get_running_app()
        if not getattr(app, "selecting_route", False):
            return super().on_touch_down(touch)
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        lat, lon = self.get_latlon_at(*touch.pos)
        if app.selected_start is None:
            app.selected_start = {"lat": lat, "lon": lon}
            self.add_marker(MapMarker(lat=lat, lon=lon))
            return True
        if app.selected_end is None:
            app.selected_end = {"lat": lat, "lon": lon}
            self.add_marker(MapMarker(lat=lat, lon=lon))
            app.sm.current = "route_window"
            return True
        return super().on_touch_down(touch)


class RouteLineLayer(MapLayer):
    """Слой карты для отрисовки маршрута красной линией."""

    def __init__(self, mapview, route_points, **kwargs):
        super().__init__(**kwargs)
        self.mapview      = mapview
        self.route_points = route_points

    def reposition(self):
        self.canvas.clear()
        if len(self.route_points) < 2:
            return
        points = []
        for lat, lon in self.route_points:
            x, y = self.mapview.get_window_xy_from(lat, lon, self.mapview.zoom)
            points.extend([x, y])
        with self.canvas:
            Color(1, 0, 0, 1)
            Line(points=points, width=3)


class CircleMarker(MapMarker):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size = (20, 20)
        with self.canvas.after:
            Color(1, 0, 0, 0.5)
            self.circle = Ellipse(size=self.size)
        self.bind(pos=self._update, size=self._update)

    def _update(self, *_):
        self.circle.pos = (
            self.center_x - self.circle.size[0] / 2,
            self.center_y - self.circle.size[1] / 2,
        )


class MapScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ext_search_mode = False
        self.place_markers   = []
        self.area_points     = []

        root = FloatLayout()

        self.map = MyMapView(
            lat=55.751244, lon=37.618423, zoom=12, size_hint=(1, 1),
            map_source=App.get_running_app().gateway.get_map_source()
        )
        root.add_widget(self.map)

        search_bar = BoxLayout(
            orientation="horizontal",
            size_hint=(0.75, None), height=100,
            pos_hint={"center_x": 0.5, "top": 0.97},
            spacing=6, padding=[14, 24, 14, 24]
        )
        with search_bar.canvas.before:
            from kivy.graphics import Color, RoundedRectangle
            Color(1, 1, 1, 0.95)
            search_bar._bg = RoundedRectangle(pos=search_bar.pos, size=search_bar.size, radius=[22])
        search_bar.bind(pos=lambda o, v: setattr(o._bg, 'pos', v),
                        size=lambda o, v: setattr(o._bg, 'size', v))

        search_icon = Label(text="🔍", size_hint=(None, 1), width=28, font_size="16sp")
        self.search_input = TextInput(
            hint_text="Поиск мест......",
            multiline=False,
            size_hint_x=1,
            background_normal="", background_active="",
            background_color=(0, 0, 0, 0),
            foreground_color=(0, 0, 0, 1),
            cursor_color=(0.3, 0.3, 0.3, 1),
            font_size="15sp",
            padding=[0, 6, 0, 6]
        )
        self.search_input.bind(on_text_validate=self._on_search)
        search_bar.add_widget(search_icon)
        search_bar.add_widget(self.search_input)
        root.add_widget(search_bar)

        self.map_label = Label(
            text="", size_hint=(None, None), size=(300, 40),
            pos_hint={"center_x": 0.5, "y": 0.12},
            color=(0.1, 0.1, 0.1, 1), font_size="13sp"
        )
        root.add_widget(self.map_label)
        self.add_widget(root)

    def _on_search(self, instance):
        query = instance.text.strip()
        if not query:
            return
        self.map_label.text = f"Поиск: {query}..."

    def _center_on_user(self, _):
        pos = get_current_position()
        if pos:
            self.map.center_on(pos[0], pos[1])

    def on_touch_down(self, touch):
        handled = super().on_touch_down(touch)
        if not self.map.collide_point(*touch.pos):
            return handled
        if touch.is_double_tap:
            lat, lon = self.map.get_latlon_at(*touch.pos)
            self.area_points.append({"lat": lat, "lon": lon})
            if len(self.area_points) == 2:
                Clock.schedule_once(lambda _: self.open_shape_popup())
            return True
        if self.ext_search_mode:
            lat, lon = self.map.get_latlon_at(*touch.pos)
            Clock.schedule_once(lambda _: self._add_touch_marker(lat, lon))
            threading.Thread(
                target=self._search_places, args=(lat, lon), daemon=True
            ).start()
            self.ext_search_mode = False
            return True
        return handled

    def _add_touch_marker(self, lat, lon):
        marker = CircleMarker(lat=lat, lon=lon)
        self.map.add_widget(marker)

    def _search_places(self, lat, lon):
        try:
            data = App.get_running_app().gateway.get_places_in_area(
                lat, lon, size="medium", shape="circle"
            )
            places = data.get("places", []) if data else []
            Clock.schedule_once(lambda _: self._show_places_on_map(places))
        except Exception as e:
            print("Ошибка поиска:", e)

    def _show_places_on_map(self, places):
        for m in self.place_markers:
            self.map.remove_widget(m)
        self.place_markers.clear()
        for p in places:
            marker = MapMarker(lat=p["lat"], lon=p["lon"])
            self.map.add_marker(marker)
            self.place_markers.append(marker)

    def open_shape_popup(self):
        layout = BoxLayout(orientation="vertical")
        btn_circle = Button(text="Круг")
        btn_square = Button(text="Прямоугольник")
        layout.add_widget(btn_circle)
        layout.add_widget(btn_square)
        popup = Popup(title="Выберите фигуру", content=layout, size_hint=(0.5, 0.5))
        btn_circle.bind(on_press=lambda _: self._calculate_area("circle", popup))
        btn_square.bind(on_press=lambda _: self._calculate_area("square", popup))
        popup.open()

    def _calculate_area(self, shape, popup):
        popup.dismiss()
        p1, p2 = self.area_points
        self.area_points = []
        center_lat = (p1["lat"] + p2["lat"]) / 2
        center_lon = (p1["lon"] + p2["lon"]) / 2

        def worker():
            data = App.get_running_app().gateway.get_places_in_area(
                center_lat, center_lon, shape=shape
            )
            def update(_):
                if not data:
                    self.map_label.text = "Ошибка расчёта площади"
                    return
                area_info = data.get("area", {})
                if shape == "circle" and area_info.get("circle"):
                    r_m = area_info["circle"]["radius_meters"]
                    km2 = math.pi * (r_m / 1000) ** 2
                else:
                    bb   = area_info.get("bounding_box", {})
                    dlat = (bb.get("max_lat", 0) - bb.get("min_lat", 0)) * 111
                    dlon = (bb.get("max_lon", 0) - bb.get("min_lon", 0)) * 111 * math.cos(
                        math.radians(center_lat)
                    )
                    km2 = dlat * dlon
                self.map_label.text = f"Площадь ({shape}): {km2:.4f} км²"
            Clock.schedule_once(update)
        threading.Thread(target=worker, daemon=True).start()


class RouteScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.route_layer = None
        layout = BoxLayout(orientation="vertical")
        self.map = MyMapView(
            lat=55.751244, lon=37.618423, zoom=12,
            map_source=App.get_running_app().gateway.get_map_source()
        )
        self.nav_label = Label(
            text="Выберите начальную и конечную точку",
            size_hint=(1, None), height=50,
            color=(1, 1, 1, 1)
        )
        btn_go = Button(text="Построить маршрут", size_hint=(1, 0.1))
        btn_go.bind(on_press=self.build_route)
        layout.add_widget(self.map)
        layout.add_widget(self.nav_label)
        layout.add_widget(btn_go)
        self.add_widget(layout)

    def set_route(self, route_id: str):
        ROUTES = {
            "Красная площадь": (55.7558, 37.6173, 55.7520, 37.6175),
            "Парк Сокольники": (55.7558, 37.6176, 55.7904, 37.6707),
            "ВДНХ":            (55.7558, 37.6176, 55.8296, 37.6348),
            "Останкино":       (55.7558, 37.6176, 55.8234, 37.6113),
            "Зарядье":         (55.7558, 37.6176, 55.7513, 37.6302),
        }
        if route_id not in ROUTES:
            return
        s_lat, s_lon, e_lat, e_lon = ROUTES[route_id]
        app = App.get_running_app()
        pos = get_current_position()
        if pos:
            app.selected_start = {"lat": pos[0], "lon": pos[1]}
        else:
            app.selected_start = {"lat": s_lat, "lon": s_lon}
        app.selected_end = {"lat": e_lat, "lon": e_lon}
        self.build_route(None)

    def build_route(self, _instance):
        app   = App.get_running_app()
        start = app.selected_start
        end   = app.selected_end
        if not start:
            pos = get_current_position()
            if pos:
                start = {"lat": pos[0], "lon": pos[1]}
                app.selected_start = start
            else:
                self.nav_label.text = "Не удалось получить текущую позицию"
                return
        if not end:
            self.nav_label.text = "Сначала выберите конечную точку на карте"
            return
        self.nav_label.text = "Строю маршрут…"

        def worker():
            data = app.gateway.get_route(
                start["lat"], start["lon"],
                end["lat"],   end["lon"],
                routing_type="fastest"
            )
            def update(_):
                if not data:
                    self.nav_label.text = "Не удалось построить маршрут"
                    return
                route = data.get("route", {})
                steps = route.get("steps", [])
                coords = []
                for step in steps:
                    sl = step.get("start_location") or step.get("start") or {}
                    if sl:
                        coords.append((sl["lat"], sl["lon"]))
                if steps:
                    el = (steps[-1].get("end_location") or steps[-1].get("end") or {})
                    if el:
                        coords.append((el["lat"], el["lon"]))
                if not coords:
                    coords = [
                        (start["lat"], start["lon"]),
                        (end["lat"],   end["lon"])
                    ]
                if self.route_layer:
                    self.map.remove_layer(self.route_layer)
                self.route_layer = RouteLineLayer(self.map, coords)
                self.map.add_layer(self.route_layer)
                self.route_layer.reposition()
                dist = data["summary"]["distance_meters"]
                dur  = data["summary"]["duration_seconds"]
                self.nav_label.text = f"Маршрут: {dist:.0f} м · ~{int(dur / 60)} мин"
            Clock.schedule_once(update)
        threading.Thread(target=worker, daemon=True).start()


class MainScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        root = BoxLayout(orientation="vertical")
        self.map_display = MapScreen()
        root.add_widget(self.map_display)
        white_bar = WhiteBar()
        root.add_widget(white_bar)
        self._bind_white_bar(white_bar)
        self.add_widget(root)

    def _bind_white_bar(self, white_bar):
        white_bar.btn_navi.bind(on_press=self._start_route)
        white_bar.btn_best.bind(on_press=self._go_to_best)

    def _start_route(self, _):
        app = App.get_running_app()
        app.selecting_route = True
        app.selected_start  = None
        app.selected_end    = None
        app.sm.current      = "route_window"

    def _go_to_best(self, _):
        App.get_running_app().sm.current = "Популярные маршруты"


class NewWindowScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(0.95, 0.95, 0.95, 1)
            self.bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._upd, size=self._upd)

        main_layout = BoxLayout(orientation="vertical", padding=[0, 0], spacing=0)

        top_bar = BoxLayout(size_hint_y=None, height=90, padding=[16, 0])
        with top_bar.canvas.before:
            Color(1, 1, 1, 1)
            top_bar._bg = Rectangle(pos=top_bar.pos, size=top_bar.size)
        top_bar.bind(pos=lambda o,v: setattr(o._bg,'pos',v),
                     size=lambda o,v: setattr(o._bg,'size',v))
        title = Label(text="Популярные маршруты", color=(0.1,0.1,0.1,1),
                      font_size="18sp", bold=True)
        btn_back = Button(
            background_normal="exit_circle.png", background_down="exit_circle.png",
            size_hint=(None, None), size=(64, 64),
            background_color=(1, 1, 1, 1), border=(0,0,0,0),
            pos_hint={"center_y": 0.7}
        )
        btn_back.bind(on_press=lambda _: setattr(
            App.get_running_app().sm, "current", "Карта"
        ))
        top_bar.add_widget(title)
        top_bar.add_widget(btn_back)
        main_layout.add_widget(top_bar)

        content = BoxLayout(orientation="vertical", size_hint_y=None,
                            spacing=18, padding=[16, 20, 16, 20])
        content.bind(minimum_height=content.setter("height"))

        routes = [
            ("Красная площадь", "red_square.png"),
            ("Парк Сокольники", "sokolniki.png"),
            ("ВДНХ",            "vdnh.png"),
            ("Останкино",       "ostankino.png"),
            ("Зарядье",         "zaryadye.png"),
        ]

        for dest, img in routes:
            card = BoxLayout(
                orientation="horizontal",
                size_hint_y=None, height=120,
                padding=[12, 14, 12, 14], spacing=12
            )
            with card.canvas.before:
                Color(1, 1, 1, 1)
                card._bg = RoundedRectangle(pos=card.pos, size=card.size, radius=[18])
            card.bind(pos=lambda o,v: setattr(o._bg,'pos',v),
                      size=lambda o,v: setattr(o._bg,'size',v))

            try:
                from kivy.uix.image import Image
                thumb = Image(source=img, size_hint=(None, 1), width=90,
                              allow_stretch=True, keep_ratio=False)
                with thumb.canvas.before:
                    Color(1, 1, 1, 1)
                    thumb._clip = RoundedRectangle(pos=thumb.pos, size=thumb.size, radius=[12])
                thumb.bind(pos=lambda o,v: setattr(o._clip,'pos',v),
                           size=lambda o,v: setattr(o._clip,'size',v))
            except Exception:
                thumb = Label(text="🗺", font_size="28sp", size_hint=(None,1), width=70)

            lbl = Label(text=dest, color=(0.1,0.1,0.1,1),
                        font_size="15sp", halign="left", valign="middle",
                        text_size=(None, None))
            lbl.bind(size=lambda o,v: setattr(o,'text_size',(v[0], None)))

            pin_anchor = AnchorLayout(anchor_x="center", anchor_y="top",
                                      size_hint=(None, 1), width=60)
            pin = Button(
                background_normal="navi.png", background_down="navi.png",
                size_hint=(None, None), size=(56, 56),
                background_color=(1, 1, 1, 1), border=(0,0,0,0)
            )
            pin_anchor.add_widget(pin)

            card.add_widget(thumb)
            card.add_widget(lbl)
            card.add_widget(pin_anchor)

            def make_handler(rid):
                def on_touch(widget, touch):
                    if widget.collide_point(*touch.pos):
                        app = App.get_running_app()
                        route_screen = app.sm.get_screen("route_window")
                        route_screen.set_route(rid)
                        app.sm.current = "route_window"
                        return True
                    return False
                return on_touch
            card.bind(on_touch_down=make_handler(dest))
            content.add_widget(card)

        scroll = ScrollView(size_hint=(1, 1))
        scroll.add_widget(content)
        main_layout.add_widget(scroll)
        self.add_widget(main_layout)

    def _upd(self, *_):
        self.bg.pos  = self.pos
        self.bg.size = self.size


class MyApp(App):
    def build(self):
        self.selecting_route = False
        self.selected_start  = None
        self.selected_end    = None
        self.search_mode     = False
        self.search_markers  = []
        self.gateway = GatewayClient(base_url=resolve_gateway_url())

        health = self.gateway.health_check()
        if health:
            print(f"✓ Gateway: {health.get('overall', '?')}")
        else:
            print("✗ API Gateway недоступен")

        self.sm = ScreenManager()
        self.sm.add_widget(MainScreen(name="Карта"))
        self.sm.add_widget(NewWindowScreen(name="Популярные маршруты"))
        self.sm.add_widget(RouteScreen(name="route_window"))

        Clock.schedule_once(lambda dt: start_gps_service(), 3)
        Clock.schedule_interval(self.update_user_position, 3)
        return self.sm

    def update_user_position(self, dt):
        pos = get_current_position()
        if not pos:
            return
        lat, lon, acc = pos
        try:
            screen = self.sm.get_screen("Карта")
            mapview = None
            for child in screen.walk():
                if isinstance(child, MapView):
                    mapview = child
                    break
            if mapview is None:
                return
            if not hasattr(self, "_user_marker"):
                self._user_marker = MapMarker(lat=lat, lon=lon)
                mapview.add_marker(self._user_marker)
            else:
                self._user_marker.lat = lat
                self._user_marker.lon = lon
            mapview.trigger_update(False)
        except Exception as e:
            print(f"update_user_position error: {e}")

    def on_stop(self):
        self.gateway.close()


if __name__ == "__main__":
    MyApp().run()