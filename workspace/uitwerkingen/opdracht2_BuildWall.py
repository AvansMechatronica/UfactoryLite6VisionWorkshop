#!/usr/bin/env python3
"""
Pick & place: een driehoekige muur bouwen uit maximaal 25 stenen.

===========================================================================
AANNAMES (pas aan waar nodig)
===========================================================================
1. Steen: 25 (lengte) x 12 (breedte) x 12 (hoogte) mm.
2. Voorraad: 5 x 5 raster. Stenen liggen met hun lengte (25 mm) langs de
   X-as. Hart-op-hart afstand (pitch): X = 30 mm, Y = 20 mm.
   Daarmee is de tussenruimte 5 mm in X en 8 mm in Y.
3. Raster-oorsprong (GRID_ORIGIN) = midden van de steen in kolom 0, rij 0,
   gemeten in het robot-coordinatenstelsel, op tafelhoogte (z = 0).
4. Muur: piramide in halfsteensverband. De onderste laag heeft N stenen,
   elke laag erboven een steen minder en een halve steen verschoven.
   Met 25 stenen is N = 6 de grootste mogelijkheid: 6+5+4+3+2+1 = 21.
   (N = 5 geeft 15 stenen.)
5. Muur-oorsprong (WALL_ORIGIN) = midden van de linker steen van de
   onderste laag, op tafelhoogte. De muur loopt langs de X-as.
6. De grijper pakt de steen in het midden van de bovenkant (TCP = midden
   bovenvlak). Plaatsen gebeurt op de bovenkant van de onderliggende laag.
7. Oriëntatie van de grijper blijft constant (geen rotatie nodig), omdat
   voorraad en muur dezelfde richting hebben.
8. Volgorde: laag voor laag van onder naar boven, binnen een laag van
   links naar rechts. Stenen worden uit het raster gepakt rij voor rij.
9. De 21 benodigde stenen liggen in de eerste 21 posities van het raster.
   Er is geen grijpersensor geconfigureerd om lege posities over te slaan.
===========================================================================
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # allow running this file directly

from dataclasses import dataclass

from xarm.wrapper import XArmAPI

import config
from libraries.xarm_support.xarm_support import (
    gripper_close as lite6_gripper_close,
    gripper_open as lite6_gripper_open,
    gripper_stop as lite6_gripper_stop,
    home_joint_angles,
)

# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------
BRICK_L = 25.0          # mm, lengte (langs X)
BRICK_W = 12.0          # mm, breedte (langs Y)
BRICK_H = 12.0          # mm, hoogte (langs Z)

GRID_ROWS = 5
GRID_COLS = 5
GRID_PITCH_X = 30.0     # mm
GRID_PITCH_Y = 20.0     # mm
GRID_ORIGIN = (0.0, 0.0, 0.0)       # midden steen [0][0], z = tafel

WALL_ORIGIN = (200.0, 0.0, 0.0)     # midden linker steen onderste laag
WALL_BASE_COUNT = 6                 # stenen in de onderste laag (6 -> 21 stenen)
JOINT_GAP = 0.5                     # mm, speling tussen stenen in een laag

APPROACH_HEIGHT = 30.0  # mm boven pak-/plaatspositie
SAFE_Z = 110.0          # mm, veilige transporthoogte (> muurhoogte 72 + steen 12 + marge)
SPEED_FAST = 100        # mm/s, vrije bewegingen
SPEED_SLOW = 20         # mm/s, laatste stuk naar pak-/plaatspositie

MAX_BRICKS = GRID_ROWS * GRID_COLS
ROLL, PITCH, YAW = 180, 0, 0


@dataclass
class Pose:
    x: float
    y: float
    z: float

    def above(self, dz: float) -> "Pose":
        return Pose(self.x, self.y, self.z + dz)

    def __str__(self) -> str:
        return f"({self.x:7.2f}, {self.y:7.2f}, {self.z:7.2f})"


# ---------------------------------------------------------------------------
# UFactory Lite 6 robotinterface
# ---------------------------------------------------------------------------
class Robot:
    """Lite6-aansturing voor bewegingen en de standaard klemgripper."""

    def __init__(self, ip: str):
        self.arm = XArmAPI(ip)
        self._connected = False

    def connect(self):
        self._check(self.arm.connect(), "Connect")
        self._connected = True
        self._check(self.arm.clean_error(), "Clear errors")
        self._check(self.arm.motion_enable(True), "Enable motion")
        self._check(self.arm.set_mode(0), "Set mode")
        self._check(self.arm.set_state(0), "Set state")

    def disconnect(self):
        if not self._connected:
            return
        try:
            lite6_gripper_stop(self.arm)
        finally:
            code = self.arm.disconnect()
            self._connected = False
            self._check(code, "Disconnect")

    def home(self):
        self._check(
            self.arm.set_servo_angle(angle=home_joint_angles.angles(), wait=True),
            "Home move",
        )

    def move_to(self, p: Pose, speed: float):
        code = self.arm.set_position(
            p.x, p.y, p.z, ROLL, PITCH, YAW, speed=speed, wait=True
        )
        if code != 0:
            raise RuntimeError(
                f"Move failed, code: {code}, error_code: {self.arm.error_code}"
            )

    def _check(self, code: int, action: str):
        if code != 0:
            raise RuntimeError(
                f"{action} failed, code: {code}, error_code: {self.arm.error_code}"
            )

    def gripper_open(self):
        lite6_gripper_open(self.arm)

    def gripper_close(self):
        lite6_gripper_close(self.arm)


# ---------------------------------------------------------------------------
# Posities berekenen
# ---------------------------------------------------------------------------
def grid_pick_poses():
    """Pakposities in de voorraad, rij voor rij (TCP = midden bovenvlak)."""
    ox, oy, oz = GRID_ORIGIN
    for row in range(GRID_ROWS):
        for col in range(GRID_COLS):
            yield Pose(ox + col * GRID_PITCH_X,
                       oy + row * GRID_PITCH_Y,
                       oz + BRICK_H)


def wall_place_poses(base_count: int):
    """Plaatsposities in de muur, laag voor laag, links naar rechts."""
    ox, oy, oz = WALL_ORIGIN
    step = BRICK_L + JOINT_GAP          # hart-op-hart in een laag
    for layer in range(base_count):
        n = base_count - layer          # stenen in deze laag
        x0 = ox + layer * step / 2      # halfsteensverband
        z = oz + (layer + 1) * BRICK_H  # bovenkant van deze steen
        for i in range(n):
            yield layer, i, Pose(x0 + i * step, oy, z)


def wall_brick_count(base_count: int) -> int:
    return base_count * (base_count + 1) // 2


# ---------------------------------------------------------------------------
# Pick & place
# ---------------------------------------------------------------------------
def pick(robot: Robot, p: Pose):
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_FAST)
    robot.gripper_open()
    robot.move_to(p, SPEED_SLOW)
    robot.gripper_close()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_SLOW)


def place(robot: Robot, p: Pose):
    robot.move_to(Pose(p.x, p.y, SAFE_Z), SPEED_FAST)
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_FAST)
    robot.move_to(p, SPEED_SLOW)
    robot.gripper_open()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_SLOW)
    robot.move_to(Pose(p.x, p.y, SAFE_Z), SPEED_FAST)


def build_wall(robot: Robot, base_count: int = WALL_BASE_COUNT):
    needed = wall_brick_count(base_count)
    if needed > MAX_BRICKS:
        raise ValueError(f"Muur met basis {base_count} vraagt {needed} stenen, "
                         f"maar er zijn er maar {MAX_BRICKS}.")

    picks = grid_pick_poses()
    robot.home()
    robot.move_to(Pose(*GRID_ORIGIN[:2], SAFE_Z), SPEED_FAST)

    for layer, idx, target in wall_place_poses(base_count):
        print(f"Laag {layer + 1}, steen {idx + 1}: plaats op {target}")
        try:
            src = next(picks)
        except StopIteration:
            raise RuntimeError("Voorraad op voordat de muur af is.")
        print(f" Pak uit raster op {src}")
        pick(robot, src)
        place(robot, target)

    robot.home()
    print(f"Klaar: {needed} stenen geplaatst, {base_count} lagen.")


if __name__ == "__main__":
    robot = Robot(config.ROBOT_IP)
    try:
        robot.connect()
        build_wall(robot)
    finally:
        robot.disconnect()
