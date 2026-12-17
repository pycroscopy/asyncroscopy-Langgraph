"""Scope, the microscope as a set of roles, and DirectScope, which reaches it through AutoScript."""

import importlib
import json
import threading
import time
from typing import Any, Callable

from .roles import MissingRole, NodeKind, Role, ScopeError, Stopped, TextEnum, check_args, roles

Values = dict[str, Any]


class Backend(TextEnum):
    DIRECT = "direct"
    MCP = "mcp"


tolerances: dict[str, float] = {
    "optics.focus": 1e-9,
    "optics.intensity": 1e-3,
    "optics.beam_tilt": 1e-6,
    "optics.beam_shift": 1e-9,
    "optics.image_shift": 1e-9,
    "aperture.c2": 1e-8,
    "optics.fov": 1e-10,
}


class Scope:
    """Validated access to one instrument's roles. Subclasses implement available, _do and _get."""

    kind: str = ""
    bench: str = ""  # which twin or microscope this is, from the config; runs keep it
    notes: str = ""  # what an author must know about this microscope, from the config
    unreadable: frozenset[str] = frozenset()

    def __init__(self) -> None:
        self.stop_flag = threading.Event()
        self.lock = threading.RLock()
        self.calls: list[dict[str, Any]] = []
        self.restoring = False
        self.first_mode = ""  # the mode a run found the microscope in, once the run has changed it
        self.lights: dict[str, Values] = {}  # the spot size and intensity each mode was left with

    def available(self) -> set[str]:
        raise NotImplementedError

    def info(self) -> Values:
        return {"backend": self.kind, "roles": sorted(self.available())}

    def _do(self, role: str, args: Values) -> Values:
        raise NotImplementedError

    def _get(self, role: str) -> Values:
        raise NotImplementedError

    def tools(self) -> dict[str, Values]:
        return {}

    def refresh(self, needed: Any = None) -> None:
        readable = [name for name in self.available() - set(self.unreadable) if roles[name].can_read]
        if readable:
            self.read("stage.move" if "stage.move" in readable else sorted(readable)[0])

    def begin(self, run_id: str, what: str, tools: Any = ()) -> None:
        pass

    def finish(self) -> None:
        """End a run: go back to the mode it found the microscope in."""
        first, self.first_mode = self.first_mode, ""
        try:
            self.enter(first)
        finally:
            self.first_mode, self.lights = "", {}

    def mode(self) -> str:
        """The microscope's present mode, tem or stem, or nothing when this scope cannot change it."""
        return ""

    def enter(self, mode: str) -> None:
        """Change to mode, so one workflow can use both. Each mode gets back the spot size and intensity it was left with."""
        now = self.mode() if mode else ""
        if now in ("", mode):
            return
        self.first_mode = self.first_mode or now
        self.lights[now] = self._light()
        self._change_mode(mode)
        if mode in self.lights:
            self._set_light(self.lights[mode])

    def _change_mode(self, mode: str) -> None:
        raise NotImplementedError

    def _light(self) -> Values:
        raise NotImplementedError

    def _set_light(self, light: Values) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def act(self, role: str, **args: Any) -> Values:
        rule = self._rule(role)
        if not rule.can_act:
            raise ScopeError(f"{role} can only be read")
        args = check_args(role, args, rule.sets)
        return self._timed(NodeKind.ACT, role, args, lambda: self._confirmed(role, args))

    def _confirmed(self, role: str, args: Values) -> Values:
        gave = self._do(role, args) or {}
        if role in tolerances and role not in self.unreadable:
            now = self._get(role)
            for name, value in args.items():
                if value is not None and abs(now[name] - value) > tolerances[role] + 0.01 * abs(value):
                    raise ScopeError(
                        f"{role} did not go where it was told: asked for {name} {value:.6g}, it is at {now[name]:.6g}; this is probably the end of its range"
                    )
        return gave

    def read(self, role: str) -> Values:
        rule = self._rule(role)
        if not rule.can_read:
            raise ScopeError(f"{role} cannot be read")
        return self._timed(NodeKind.READ, role, {}, lambda: self._get(role))

    def use(self, name: str, args: Values, limit: float) -> Values:
        if name not in self.tools():
            raise MissingRole(f"no connected server has the tool {name}")
        return self._timed(NodeKind.TOOL, name, args, lambda: self._use(name, args, limit))

    def _use(self, name: str, args: Values, limit: float) -> Values:
        raise NotImplementedError

    def _rule(self, role: str) -> Role:
        if role not in roles:
            raise MissingRole(f"there is no role {role}; roles: {', '.join(roles)}")
        if role not in self.available():
            raise MissingRole(f"this microscope has nothing for the role {role}")
        return roles[role]

    def _timed(self, how: NodeKind, role: str, args: Values, call: Callable[[], Values]) -> Values:
        with self.lock:
            if self.stop_flag.is_set() and not self.restoring:
                raise Stopped("the run was stopped")
            started = time.perf_counter()
            error = ""
            try:
                return call()
            except Exception as problem:
                error = str(problem)
                if isinstance(problem, ScopeError):
                    raise
                raise ScopeError(f"{how} {role} failed: {error}") from problem
            finally:
                self.calls.append(
                    {
                        "how": how,
                        "role": role,
                        "args": args,
                        "seconds": round(time.perf_counter() - started, 3),
                        "error": error,
                    }
                )


class DirectScope(Scope):
    """Roles on an AutoScript TEM client. It refuses any server that does not call itself a twin."""

    kind = Backend.DIRECT

    def __init__(self, microscope: Any, owned: bool = False) -> None:
        super().__init__()
        self.m = microscope
        self.owned = owned
        version = str(microscope.service.autoscript.server.version)
        if "Twin" not in version:
            raise ScopeError(
                f"direct mode only runs on a known simulator, and this server says it is {version!r}; use asyncroscopy's MCP server for a real microscope"
            )
        self.version = version
        self.st = importlib.import_module("autoscript_tem_microscope_client.structures")
        self.en = importlib.import_module("autoscript_tem_microscope_client.enumerations")

    def available(self) -> set[str]:
        return set(roles)

    def info(self) -> Values:
        return {**super().info(), "server": self.version, "simulated": True}

    def close(self) -> None:
        if self.owned:
            self.m.disconnect()

    def mode(self) -> str:
        return str(self.m.optics.optical_mode).rsplit(".", 1)[-1].lower()

    def _change_mode(self, mode: str) -> None:
        self.m.optics.optical_mode = self.en.OpticalMode.STEM if mode == "stem" else self.en.OpticalMode.TEM

    def _light(self) -> Values:
        return {"spot_size": self.m.optics.spot_size_index, "intensity": float(self.m.optics.intensity)}

    def _set_light(self, light: Values) -> None:
        self.m.optics.spot_size_index = light["spot_size"]
        self.m.optics.intensity = light["intensity"]

    def _picture(self, frame: Any) -> Values:
        return {"image": frame.data, "pixel_m": float(frame.metadata.binary_result.pixel_size.x), "key": ""}

    def _do(self, role: str, a: Values) -> Values:
        m, st, en = self.m, self.st, self.en
        optics = m.optics
        if role == "acquire.image":
            self.enter("tem")
            return self._picture(
                m.acquisition.acquire_camera_image(en.CameraType.BM_CETA, a["size"], a["exposure_s"])
            )
        if role in ("acquire.scan", "optics.fov", "beam.place", "acquire.spectrum", "acquire.diffraction"):
            return self._stem(role, a)
        if role == "optics.focus":
            optics.focusing.tem.defocus = a["defocus_m"]
        elif role == "optics.magnification":
            steps = list(optics.magnification.available_values)
            optics.magnification.value = min(steps, key=lambda v: abs(v.nominal - a["magnification"]))
        elif role == "optics.intensity":
            optics.intensity = a["intensity"]
        elif role == "optics.beam_tilt":
            optics.deflectors.beam_tilt = st.Point(a["x_rad"], a["y_rad"])
        elif role == "optics.beam_shift":
            optics.deflectors.beam_shift = st.Point(a["x_m"], a["y_m"])
        elif role == "optics.image_shift":
            optics.deflectors.image_shift = st.Point(a["x_m"], a["y_m"])
        elif role == "aperture.c2":
            optics.aperture_mechanisms.C2.position = st.Point(a["x_m"], a["y_m"])
        elif role == "stage.move":
            axes = {k.split("_")[0]: v for k, v in a.items() if v is not None}
            if axes:
                m.specimen.stage.absolute_move(st.StagePosition(**axes))
        elif role == "beam.blank":
            optics.blanker.blank() if a["blanked"] else optics.blanker.unblank()
        return {}

    def _stem(self, role: str, a: Values) -> Values:
        m, st, en = self.m, self.st, self.en
        self.enter("stem")
        if role == "optics.fov":
            m.optics.scan_field_of_view = a["fov_m"]
        elif role == "beam.place":
            m.optics.paused_scan_beam_position = st.Point(a["x"], a["y"])
        elif role == "acquire.scan":
            if a["fov_m"] is not None:
                m.optics.scan_field_of_view = a["fov_m"]
            return self._picture(
                m.acquisition.acquire_stem_image(
                    a["detector"] or en.DetectorType.HAADF, a["size"], a["dwell_s"]
                )
            )
        elif role == "acquire.diffraction":
            lengths, before = m.optics.camera_length, m.optics.camera_length.value
            try:
                lengths.value = min(
                    lengths.available_values, key=lambda v: abs(v.nominal - a["camera_length_m"])
                )
                got = m.acquisition.acquire_camera_image(en.CameraType.BM_CETA, a["size"], a["exposure_s"])
            finally:
                lengths.value = before
            volts = float(m.optics.acceleration_voltage.value)
            wavelength = 1.226426e-9 / (volts * (1 + 9.78476e-7 * volts)) ** 0.5
            return {
                "image": got.data,
                "pixel_rad": float(got.metadata.binary_result.pixel_size.x) * wavelength,
                "key": "",
            }
        elif role == "acquire.spectrum":
            width = 10.0
            got = m.analysis.eds.acquire_spectrum(
                st.EdsAcquisitionSettings(
                    a["detector"] or en.EdsDetectorType.SUPER_X,
                    width,
                    1e-6,
                    a["exposure_s"],
                    en.ExposureTimeType.LIVE_TIME,
                )
            )
            return {"counts": got.data, "channel_ev": width, "offset_ev": 0.0, "key": ""}
        return {}

    def _get(self, role: str) -> Values:
        optics = self.m.optics
        if role == "optics.focus":
            return {"defocus_m": float(optics.focusing.tem.defocus)}
        if role == "optics.magnification":
            return {"magnification": float(optics.magnification.value.nominal)}
        if role in ("optics.fov", "beam.place"):
            # STEM-only; a read for restore must not leave a TEM run in STEM
            was = self.mode()
            self.enter("stem")
            try:
                if role == "optics.fov":
                    return {"fov_m": float(optics.scan_field_of_view)}
                p = optics.paused_scan_beam_position
                return {"x": float(p.x), "y": float(p.y)}
            finally:
                self.enter(was)
        if role == "optics.intensity":
            return {"intensity": float(optics.intensity)}
        if role == "optics.beam_tilt":
            p = optics.deflectors.beam_tilt
            return {"x_rad": float(p.x), "y_rad": float(p.y)}
        if role in ("optics.beam_shift", "optics.image_shift", "aperture.c2"):
            p = {
                "optics.beam_shift": lambda: optics.deflectors.beam_shift,
                "optics.image_shift": lambda: optics.deflectors.image_shift,
                "aperture.c2": lambda: optics.aperture_mechanisms.C2.position,
            }[role]()
            return {"x_m": float(p.x), "y_m": float(p.y)}
        if role == "stage.move":
            p = self.m.specimen.stage.position
            return {
                name: None if value is None else float(value)
                for name, value in (("x_m", p.x), ("y_m", p.y), ("z_m", p.z), ("a_rad", p.a), ("b_rad", p.b))
            }
        if role == "beam.blank":
            return {"blanked": bool(optics.blanker.is_beam_blanked)}
        raise MissingRole(role)


def connect(address: str) -> "DirectScope":
    """The AutoScript microscope or twin at host:port."""
    client = importlib.import_module("autoscript_tem_microscope_client").TemMicroscopeClient()
    host, port = address.rsplit(":", 1)
    client.connect(host, int(port))
    return DirectScope(client, owned=True)


def plain(value: Any, limit: int | None = 40) -> Any:
    if hasattr(value, "shape") and getattr(value, "ndim", 0):
        return {
            "array": list(value.shape),
            "mean": round(float(value.mean()), 6),
            "std": round(float(value.std()), 6),
        }
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, dict):
        return {str(k): plain(v, limit) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        shown = [plain(v, limit) for v in (value if limit is None else value[:limit])]
        return shown if limit is None or len(value) <= limit else shown + [f"... {len(value) - limit} more"]
    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)
