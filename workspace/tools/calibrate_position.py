"""Uitgeklede kalibratietool: posities bepalen met het kalibratiegereedschap.

Vereenvoudigde variant van calibrate_workspace.py (zonder camera en zonder
opslaan van de workspace). Handig om bijvoorbeeld de twee
tray-kalibratiepunten (TRAY_CAL_TOP_LEFT / TRAY_CAL_BOTTOM_RIGHT in
uitwerkingen/opdracht2_BuildWall.py) te bepalen.

Werking:
- De robot gaat in mode 2: je kunt hem met de hand bewegen.
- Zolang je beweegt, wordt elke 0,5 s gecontroleerd of het gereedschap
  loodrecht staat (roll 180 +/- 2 graden, pitch 0 +/- 2 graden).
- Spatiebalk: toon de huidige positie (X, Y, Z in mm; roll, pitch, yaw in
  graden), plus een regel (x, y, z) om direct in je code te plakken.
- q: programma beeindigen.
"""
import msvcrt
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # allow running this file directly
import config

from xarm.wrapper import XArmAPI


ROBOT_IP = config.ROBOT_IP  # IP-adres aanpassen in workspace/config.py
POLL_INTERVAL_SECONDS = 0.5
warning_sequence = 0  # volgnummer, zodat je ziet dat er nieuwe waarschuwingen bijkomen
ORIENTATION_TOLERANCE = 2.0  # graden, toegestane afwijking van loodrecht


def check_command(code, command):
    if code != 0:
        raise RuntimeError(f"{command} failed with code {code}")


def orientation_warning(position):
    """Geef een genummerde waarschuwing als het gereedschap niet loodrecht staat, anders ""."""
    global warning_sequence
    warnings = []
    roll_deviation = abs((position[3] - 180 + 180) % 360 - 180)
    pitch_deviation = abs((position[4] + 180) % 360 - 180)

    if roll_deviation > ORIENTATION_TOLERANCE:
        warnings.append(f"roll={position[3]:.2f} deg (expected 180 +/- {ORIENTATION_TOLERANCE:g} deg)")
    if pitch_deviation > ORIENTATION_TOLERANCE:
        warnings.append(f"pitch={position[4]:.2f} deg (expected 0 +/- {ORIENTATION_TOLERANCE:g} deg)")
    if not warnings:
        return ""
    warning_sequence += 1
    return f"WARNING #{warning_sequence} not perpendicular: " + ", ".join(warnings)


def clear_line():
    print("\r" + " " * 40 + "\r", end="", flush=True)


def show_result(robot, number):
    code, position = robot.get_position()
    check_command(code, "Reading robot position")
    x, y, z, roll, pitch, yaw = position
    clear_line()
    print(f"Position {number}: X={x:.2f}, Y={y:.2f}, Z={z:.2f}, "
          f"roll={roll:.2f}, pitch={pitch:.2f}, yaw={yaw:.2f}")
    print(f"  (x, y, z) = ({x:.1f}, {y:.1f}, {z:.1f})")
    warning = orientation_warning(position)
    if warning:
        print("  " + warning)
    else:
        print("  Orientation OK (perpendicular)")


def main():
    robot = XArmAPI(ROBOT_IP)
    try:
        robot.connect()
        check_command(robot.clean_error(), "Clearing robot errors")
        check_command(robot.motion_enable(True), "Enabling robot motion")
        check_command(robot.set_mode(2), "Setting robot mode to 2")
        check_command(robot.set_state(0), "Setting robot state to 0")

        print("Move the calibration tool by hand.")
        print("Press SPACE to show the current position, q to quit.\n")

        spinner_frames = ("|", "\\", "-", "/")
        frame_index = 0
        number = 0
        while True:
            if msvcrt.kbhit():
                key = msvcrt.getwch()
                if key.lower() == "q":
                    break
                if key == " ":
                    number += 1
                    show_result(robot, number)
                    continue

            code, position = robot.get_position()
            if code != 0:
                clear_line()
                print(f"Could not read robot position, code {code}", flush=True)
            else:
                warning = orientation_warning(position)
                if warning:
                    clear_line()
                    print(warning, flush=True)
            print(f"\rMoving robot by hand {spinner_frames[frame_index]}", end="", flush=True)
            frame_index = (frame_index + 1) % len(spinner_frames)
            time.sleep(POLL_INTERVAL_SECONDS)
    finally:
        clear_line()
        robot.set_mode(0)
        robot.set_state(0)
        robot.disconnect()
        print("Stopped.")


if __name__ == "__main__":
    main()
