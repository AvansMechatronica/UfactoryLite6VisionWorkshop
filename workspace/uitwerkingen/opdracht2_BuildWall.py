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
3. Kalibratie: de pakpositie (TCP, midden bovenvlak) van de steen
   linksboven (kolom 0, rij 0) en rechtsonder (kolom 4, rij 4) is met de
   robot bepaald (TRAY_CAL_TOP_LEFT / TRAY_CAL_BOTTOM_RIGHT). De tray mag
   scheef liggen: positie en draaiing van alle stenen worden daaruit
   berekend (zie tray_pose()). De lijn tussen de twee punten is de
   diagonaal van het raster; de nominale diagonaalhoek (atan2(80, 120)
   = 33,7 graden) wordt ervan afgetrokken om de draaiing van de tray te
   krijgen.
4. Muur: piramide in halfsteensverband. De onderste laag heeft N stenen,
   elke laag erboven een steen minder en een halve steen verschoven.
   Met 25 stenen is N = 6 de grootste mogelijkheid: 6+5+4+3+2+1 = 21.
   (N = 5 geeft 15 stenen.)
5. Muur-oorsprong (WALL_ORIGIN) = midden van de linker steen van de
   onderste laag, op tafelhoogte. De muur loopt in de richting WALL_ANGLE
   (graden linksom vanaf de X-as; 90 = langs +Y).
6. De grijper pakt de steen in het midden van de bovenkant (TCP = midden
   bovenvlak). Plaatsen gebeurt op de bovenkant van de onderliggende laag.
7. Bij het pakken draait de grijper (yaw) mee met de tray, zodat de
   bekken haaks op de lengte van de steen staan. Bij het plaatsen is de
   yaw YAW + WALL_ANGLE, zodat de steen in de lengterichting van de muur
   ligt.
8. Volgorde: laag voor laag van onder naar boven, binnen een laag van
   links naar rechts. Stenen worden uit het raster gepakt rij voor rij.
9. De 21 benodigde stenen liggen in de eerste 21 posities van het raster.
   Er is geen grijpersensor geconfigureerd om lege posities over te slaan.
===========================================================================
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # allow running this file directly

import math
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

# Kalibratie: pakpositie (x, y, z) in mm, robotcoordinaten, van de TCP op het
# midden van het bovenvlak van de steen linksboven en rechtsonder.
# VUL HIER DE GEMETEN WAARDEN IN.
TRAY_CAL_TOP_LEFT = (310.0, -92.5, 90.0  )         # kolom 0, rij 0
TRAY_CAL_BOTTOM_RIGHT = (365.0, 39.2, 90.0 )  # kolom 4, rij 4
# Richting van de rijen t.o.v. de kolommen. Kolom 0 -> 4 = lengterichting van
# de stenen (pitch 30), rij 0 -> 4 = breedterichting (pitch 20). Van bovenaf:
#  +1: rij 0 -> rij 4 ligt 90 graden linksom van kolom 0 -> kolom 4
#      (bv. kolommen langs +X en rijen langs +Y van de robot)
#  -1: rij 0 -> rij 4 ligt 90 graden rechtsom
#      (bv. kolommen langs +Y en rijen langs +X: de stenen liggen met hun
#      lengte langs de Y-as van de robot, zoals in de huidige opstelling)
# Twee punten kunnen dit verschil niet zien: met de verkeerde waarde komt de
# tray ~67 graden verkeerd gedraaid uit. Controleer met
#   python opdracht2_BuildWall.py --test
GRID_ROW_SIGN = -1
CAL_TOLERANCE = 3.0     # mm, toegestane afwijking gemeten vs nominale diagonaal

TRAY_FLOOR = 2.0        # mm, dikte bodem tray onder de stenen (tray_5x5.stl)
TABLE_Z = TRAY_CAL_TOP_LEFT[2] - BRICK_H - TRAY_FLOOR   # tafelhoogte, afgeleid uit kalibratie
WALL_ORIGIN = (225.0, -70.0, TABLE_Z)  # midden linker steen onderste laag, z = tafel
WALL_ANGLE = 90.0                   # graden, richting van de muur (0 = +X, 90 = +Y)
WALL_BASE_COUNT = 6                 # stenen in de onderste laag (6 -> 21 stenen)
JOINT_GAP = 0.5                     # mm, speling tussen stenen in een laag

APPROACH_HEIGHT = 30.0  # mm boven pak-/plaatspositie
SAFE_Z = 200.0          # mm, veilige transporthoogte (> bovenkant muur ~TABLE_Z + 72 + steen 12 + marge)
SPEED_FAST = 100        # mm/s, vrije bewegingen
SPEED_SLOW = 20         # mm/s, laatste stuk naar pak-/plaatspositie

MAX_BRICKS = GRID_ROWS * GRID_COLS
ROLL, PITCH, YAW = 180, 0, 0    # YAW: steen ligt met lengte langs de X-as


@dataclass
class Pose:
    x: float
    y: float
    z: float
    yaw: float = YAW    # graden, draaiing van de grijper om de Z-as

    def above(self, dz: float) -> "Pose":
        return Pose(self.x, self.y, self.z + dz, self.yaw)

    def at_z(self, z: float) -> "Pose":
        return Pose(self.x, self.y, z, self.yaw)

    def __str__(self) -> str:
        return (f"({self.x:7.2f}, {self.y:7.2f}, {self.z:7.2f}, "
                f"yaw {self.yaw:6.1f})")


# ---------------------------------------------------------------------------
# UFactory Lite 6 robotinterface
# ---------------------------------------------------------------------------
class Robot:
    """Lite6-aansturing voor bewegingen en de standaard klemgripper."""

    def __init__(self, ip: str):
        self.arm = XArmAPI(ip)
        self._connected = False

    def connect(self):
        # arm.connect() geeft None terug (geen code); controleer via .connected
        self.arm.connect()
        if not self.arm.connected:
            raise RuntimeError("Connect failed: robot not reachable")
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
            self.arm.disconnect()
            self._connected = False

    def home(self):
        self._check(
            self.arm.set_servo_angle(angle=home_joint_angles.angles(), wait=True),
            "Home move",
        )

    def move_to(self, p: Pose, speed: float):
        code = self.arm.set_position(
            p.x, p.y, p.z, ROLL, PITCH, p.yaw, speed=speed, wait=True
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
def normalize_yaw(deg: float) -> float:
    """Breng een hoek naar [-90, 90) graden.

    De klemgripper is symmetrisch: 180 graden gedraaid pakt hij de steen
    precies hetzelfde. Zo hoeft pols (joint 6) nooit ver te draaien.
    """
    return (deg + 90.0) % 180.0 - 90.0


def tray_pose(top_left=TRAY_CAL_TOP_LEFT, bottom_right=TRAY_CAL_BOTTOM_RIGHT):
    """Bepaal de draaiing van de tray uit de twee kalibratiepunten.

    De lijn linksboven -> rechtsonder is de diagonaal van het raster.
    Nominaal (tray recht) heeft die diagonaal de hoek
        atan2(rijen * pitch_y, kolommen * pitch_x) = atan2(80, 120).
    Het verschil tussen de gemeten en de nominale hoek is de draaiing
    van de tray.

    Geeft (theta, middelpunt) terug: theta in radialen, middelpunt =
    (x, y, z) halverwege de twee kalibratiepunten (midden van het raster).
    """
    dx = bottom_right[0] - top_left[0]
    dy = bottom_right[1] - top_left[1]
    nom_x = (GRID_COLS - 1) * GRID_PITCH_X
    nom_y = GRID_ROW_SIGN * (GRID_ROWS - 1) * GRID_PITCH_Y

    measured = math.hypot(dx, dy)
    nominal = math.hypot(nom_x, nom_y)
    if abs(measured - nominal) > CAL_TOLERANCE:
        raise ValueError(
            f"Kalibratie klopt niet: afstand tussen de punten is {measured:.1f} mm, "
            f"verwacht {nominal:.1f} mm. Controleer TRAY_CAL_* en GRID_ROW_SIGN.")

    theta = math.atan2(dy, dx) - math.atan2(nom_y, nom_x)
    theta = math.atan2(math.sin(theta), math.cos(theta))   # naar [-pi, pi]
    center = tuple((a + b) / 2 for a, b in zip(top_left, bottom_right))
    return theta, center


def grid_pick_poses(top_left=TRAY_CAL_TOP_LEFT, bottom_right=TRAY_CAL_BOTTOM_RIGHT):
    """Pakposities in de voorraad, rij voor rij (TCP = midden bovenvlak).

    Elke steen ligt in het tray-assenstelsel op (kolom * pitch_x,
    rij * pitch_y). Die positie wordt rond het midden van het raster
    gedraaid over theta en verschoven naar het gemeten middelpunt; zo
    wordt een kleine meetfout gelijk over beide kalibratiepunten verdeeld.
    De hoogte wordt lineair tussen de twee kalibratiepunten
    geinterpoleerd (de tray mag ook iets hellen).
    """
    theta, (cx, cy, cz) = tray_pose(top_left, bottom_right)
    c, s = math.cos(theta), math.sin(theta)
    mid_col = (GRID_COLS - 1) / 2
    mid_row = (GRID_ROWS - 1) / 2
    dz = bottom_right[2] - top_left[2]
    yaw = normalize_yaw(YAW + math.degrees(theta))
    for row in range(GRID_ROWS):
        for col in range(GRID_COLS):
            lx = (col - mid_col) * GRID_PITCH_X
            ly = GRID_ROW_SIGN * (row - mid_row) * GRID_PITCH_Y
            # fractie langs de diagonaal (0 = linksboven, 1 = rechtsonder)
            t = ((col / (GRID_COLS - 1)) + (row / (GRID_ROWS - 1))) / 2
            yield Pose(cx + c * lx - s * ly,
                       cy + s * lx + c * ly,
                       top_left[2] + t * dz,
                       yaw)


def wall_place_poses(base_count: int):
    """Plaatsposities in de muur, laag voor laag, links naar rechts."""
    ox, oy, oz = WALL_ORIGIN
    step = BRICK_L + JOINT_GAP          # hart-op-hart in een laag
    ux = math.cos(math.radians(WALL_ANGLE))   # eenheidsvector langs de muur
    uy = math.sin(math.radians(WALL_ANGLE))
    yaw = normalize_yaw(YAW + WALL_ANGLE)     # steen in lengterichting muur
    for layer in range(base_count):
        n = base_count - layer          # stenen in deze laag
        d0 = layer * step / 2           # halfsteensverband
        z = oz + (layer + 1) * BRICK_H  # bovenkant van deze steen
        for i in range(n):
            d = d0 + i * step           # afstand langs de muur
            yield layer, i, Pose(ox + d * ux, oy + d * uy, z, yaw)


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
    robot.move_to(p.at_z(SAFE_Z), SPEED_FAST)
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_FAST)
    robot.move_to(p, SPEED_SLOW)
    robot.gripper_open()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_SLOW)
    robot.move_to(p.at_z(SAFE_Z), SPEED_FAST)


def build_wall(robot: Robot, base_count: int = WALL_BASE_COUNT):
    needed = wall_brick_count(base_count)
    if needed > MAX_BRICKS:
        raise ValueError(f"Muur met basis {base_count} vraagt {needed} stenen, "
                         f"maar er zijn er maar {MAX_BRICKS}.")

    picks = grid_pick_poses()          # controleert ook de kalibratie
    first = Pose(*TRAY_CAL_TOP_LEFT)
    robot.home()
    robot.move_to(first.at_z(SAFE_Z), SPEED_FAST)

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


def print_tray():
    """Toon de berekende pakposities zonder robot (python ... --test)."""
    theta, center = tray_pose()
    print(f"Tray gedraaid over {math.degrees(theta):.2f} graden, "
          f"midden raster op ({center[0]:.1f}, {center[1]:.1f}, {center[2]:.1f})")
    poses = list(grid_pick_poses())
    for i, p in enumerate(poses):
        print(f" rij {i // GRID_COLS}, kolom {i % GRID_COLS}: {p}")
    print(f"Muur in richting {WALL_ANGLE:g} graden:")
    for layer, i, p in wall_place_poses(WALL_BASE_COUNT):
        print(f" laag {layer + 1}, steen {i + 1}: {p}")


if __name__ == "__main__":
    if "--test" in sys.argv:
        print_tray()
        sys.exit(0)
    robot = Robot(config.ROBOT_IP)
    try:
        robot.connect()
        build_wall(robot)
    finally:
        robot.disconnect()
