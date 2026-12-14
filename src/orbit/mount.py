"""Safe software-only azimuth/elevation mount simulator; no hardware interfaces."""
from __future__ import annotations
import math, os, threading, time
from typing import Callable

class MountSafetyError(ValueError):
    """A requested simulator action violates a software safety interlock."""

def _number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value):
        raise MountSafetyError(f"{field} must be a finite number")
    return float(value)

def azimuth_elevation_to_vector(azimuth_deg: float, elevation_deg: float) -> tuple[float,float,float]:
    """Convert north-zero, east-positive azimuth/elevation to an ENU unit vector."""
    az, el = math.radians(azimuth_deg % 360.0), math.radians(elevation_deg)
    horizontal = math.cos(el)
    return horizontal*math.sin(az), horizontal*math.cos(az), math.sin(el)

def angular_separation_deg(azimuth_a_deg: float, elevation_a_deg: float,
                           azimuth_b_deg: float, elevation_b_deg: float) -> float:
    a=azimuth_elevation_to_vector(azimuth_a_deg,elevation_a_deg)
    b=azimuth_elevation_to_vector(azimuth_b_deg,elevation_b_deg)
    return math.degrees(math.acos(max(-1.0,min(1.0,sum(x*y for x,y in zip(a,b))))))

class MountSimulator:
    """Two-axis time-based simulator with soft limits and a latched emergency stop."""
    def __init__(self, *, elevation_limits=(0.0,90.0), azimuth_rate_dps=5.0,
                 elevation_rate_dps=3.0, clock: Callable[[],float]=time.monotonic):
        low,high=(_number(v,"elevation limit") for v in elevation_limits)
        if low>=high or low<0 or high>90: raise ValueError("Elevation limits must be ordered within 0 to 90 degrees")
        self.elevation_limits=(low,high)
        self.azimuth_rate_dps=_number(azimuth_rate_dps,"azimuth_rate_dps")
        self.elevation_rate_dps=_number(elevation_rate_dps,"elevation_rate_dps")
        if self.azimuth_rate_dps<=0 or self.elevation_rate_dps<=0: raise ValueError("Slew rates must be greater than zero")
        self._clock=clock; self._lock=threading.RLock()
        self._azimuth=0.0
        self._elevation=self.elevation_limits[0]
        self._target_azimuth=0.0
        self._target_elevation=self._elevation
        self._last_tick=clock(); self._state="idle"; self._emergency_stop=False

    @classmethod
    def from_env(cls):
        return cls(elevation_limits=(float(os.getenv("ORBIT_MOUNT_ELEVATION_MIN_DEG","0")),
                                     float(os.getenv("ORBIT_MOUNT_ELEVATION_MAX_DEG","90"))),
                   azimuth_rate_dps=float(os.getenv("ORBIT_MOUNT_AZIMUTH_RATE_DPS","5")),
                   elevation_rate_dps=float(os.getenv("ORBIT_MOUNT_ELEVATION_RATE_DPS","3")))

    @staticmethod
    def _az_delta(current,target): return (target-current+180.0)%360.0-180.0

    def _advance(self):
        now=self._clock(); elapsed=max(0.0,now-self._last_tick); self._last_tick=now
        if self._state!="moving" or elapsed==0: return
        az_delta=self._az_delta(self._azimuth,self._target_azimuth)
        el_delta=self._target_elevation-self._elevation
        az_step=self.azimuth_rate_dps*elapsed; el_step=self.elevation_rate_dps*elapsed
        self._azimuth=(self._azimuth+math.copysign(min(abs(az_delta),az_step),az_delta))%360.0
        if el_delta: self._elevation+=math.copysign(min(abs(el_delta),el_step),el_delta)
        if abs(self._az_delta(self._azimuth,self._target_azimuth))<1e-8 and abs(self._elevation-self._target_elevation)<1e-8:
            self._azimuth,self._elevation=self._target_azimuth,self._target_elevation; self._state="idle"

    def status(self):
        with self._lock:
            self._advance()
            azd=self._az_delta(self._azimuth,self._target_azimuth); eld=self._target_elevation-self._elevation
            eta=max(abs(azd)/self.azimuth_rate_dps,abs(eld)/self.elevation_rate_dps)
            return {"mode":"simulation","hardware_connected":False,"state":self._state,
                    "emergency_stop":self._emergency_stop,
                    "position":{"azimuth_deg":round(self._azimuth,3),"elevation_deg":round(self._elevation,3)},
                    "target":{"azimuth_deg":round(self._target_azimuth,3),"elevation_deg":round(self._target_elevation,3)},
                    "limits":{"azimuth_min_deg":0.0,"azimuth_max_deg":360.0,
                              "elevation_min_deg":self.elevation_limits[0],"elevation_max_deg":self.elevation_limits[1]},
                    "rates":{"azimuth_deg_per_second":self.azimuth_rate_dps,"elevation_deg_per_second":self.elevation_rate_dps},
                    "estimated_seconds_remaining":round(eta,2) if self._state=="moving" else 0.0,
                    "notice":"SIMULATION ONLY — no physical mount or motor hardware is connected."}

    def move(self,azimuth_deg,elevation_deg):
        az=_number(azimuth_deg,"azimuth_deg"); el=_number(elevation_deg,"elevation_deg")
        if not 0<=az<=360: raise MountSafetyError("azimuth_deg must be between 0 and 360")
        if not self.elevation_limits[0]<=el<=self.elevation_limits[1]:
            raise MountSafetyError(f"elevation_deg must be between {self.elevation_limits[0]:g} and {self.elevation_limits[1]:g}")
        with self._lock:
            self._advance()
            if self._emergency_stop: raise MountSafetyError("Emergency stop is latched. Reset it before moving.")
            self._target_azimuth,self._target_elevation=az%360.0,el
            moving=abs(self._az_delta(self._azimuth,self._target_azimuth))>1e-8 or abs(self._elevation-el)>1e-8
            self._state="moving" if moving else "idle"; self._last_tick=self._clock()
            return self.status()

    def stop(self,*,emergency=False):
        with self._lock:
            self._advance(); self._target_azimuth,self._target_elevation=self._azimuth,self._elevation
            self._state="emergency_stopped" if emergency else "stopped"
            if emergency: self._emergency_stop=True
            self._last_tick=self._clock()
            return self.status()

    def reset_emergency_stop(self):
        with self._lock:
            self._advance(); self._emergency_stop=False
            self._target_azimuth,self._target_elevation=self._azimuth,self._elevation
            self._state="idle"; self._last_tick=self._clock()
            return self.status()
