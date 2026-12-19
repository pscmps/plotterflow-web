"""Waveshare RP2350-GEEK + XL330-M077-T helical differential pen plotter.

Values marked "calibrate" must be confirmed on the real machine.
"""

BOARD = "rp2350-geek-xl330-helical"
BOARD_NAME = "Waveshare RP2350-GEEK"

# DYNAMIXEL bus. The baud rate is intentionally left at the factory value.
DXL_DATA_PIN = 2
DXL_BAUDRATE = 57_600
DXL_TIMEOUT_MS = 100
A_ID = 1  # Shaft A: meshes with C, drives the carriage (Y) differentially.
B_ID = 2  # Shaft B: fixed nut, drives the gantry (X).
# Multi-turn is required (A turns ~5.3 rev, B ~3.3 rev over the card area).
# 5 = Current-based Position: multi-turn like 4, plus a force cap (Goal Current)
#     so a wrong origin or a jam does not push hard; also the basis for homing
#     against an end stop later. 4 = Extended Position (no cap).
# Writing the mode touches EEPROM, so it is only done when the servo reports another mode.
SERVO_MODE = 5
# Mode 5 starts with P = 200 (RAM), half of mode 4: 1.7 mm of error gave only ~190 mA,
# too weak to leave a wall. Written on every M17. Lower it if the axes buzz; 0 = leave it.
POSITION_P_GAIN = 800
AUTO_SET_EXTENDED_MODE = True  # set SERVO_MODE automatically on M17
GOAL_CURRENT_MA = 1750         # force cap per servo (M906 S<mA>); 1750 = XL330 Current Limit (no extra cap yet)

# Servo family on the DATA pin: "xl330" (default) or "sts3215" (spare backend for
# Feetech STS3215, e.g. the Open Duck Mini servo). Same wiring, same A/B IDs.
# STS3215 needs its own supply (7.4 V class) and multi-turn (EEPROM Phase bit4).
SERVO_TYPE = "xl330"
STS_BAUDRATE = 1_000_000       # STS3215 factory default
STS_TIMEOUT_MS = 20
STS_MAX_RPM = 40.0             # STS3215 no-load ~45 rpm at 7.4 V
STS_AUTO_MULTITURN = False     # True: set Phase bit4 (EEPROM) on M17 if missing

# Kinematics: X = B, Y = A - B (README of the helical drive).
# Card-size plotter (OD10 screws, fusion-small-parts checks/fusion_card_plotter_od10.py):
# the OD15 lead 40.045 scaled by 10/15. The large OD15 machine used 40.045.
LEAD_MM = 26.6966              # mm per shaft revolution (A, B and C).
PULSES_PER_REV = 4096
# Origin: lower-right corner of the drawing area seen from above with the control
# panel at the bottom; X+ away from the panel, Y+ away from the A/B screws.
# To reverse Y only, flip A_DIRECTION and COUPLING_SIGN together.
A_DIRECTION = -1               # card plotter: Y ran the wrong way with +1/+1.
B_DIRECTION = 1                # calibrate: flip to -1 if X moves backwards.
COUPLING_SIGN = -1             # A must turn like B when only X moves; flip if the carriage drifts.

# Soft limits relative to the power-on origin (mechanism aligned by hand).
# Card plotter: start with the pen over the lower-left corner of the drawing area
# (card 91 x 55 minus a 2 mm border = 87 x 51). 1 mm of slack on every side; the
# mechanism travels about X 91 / Y 57, so a wrong origin still stops near the ends.
X_MIN_MM = -1.0
X_MAX_MM = 88.0
Y_MIN_MM = -1.0
Y_MAX_MM = 52.0

# Homing against the end walls ($H, homing.py): X- (towards the panel), then Y- (towards
# the A/B screws). Offset = wall to X0 / Y0; CAD: the drawing area is centred in a pen
# travel of about 88.3 x 50.9 mm, so X has ~0.65 mm and Y almost nothing to spare.
# The 45 deg screws wedge into the wall when pushed hard (600 mA at 600 mm/min did),
# so touch gently and pull back with more force than was used to touch.
# The force follows the position error (about 450 mA per mm at P gain 800), so the
# allowed lag must match the current: the carriage (shimmed, tight) needs both higher.
HOME_CURRENT_X_MA = 400        # force cap while running towards the gantry wall
HOME_CURRENT_Y_MA = 1200       # same for the carriage
HOME_LAG_X_MM = 0.5            # standing still this far behind the command = wall
HOME_LAG_Y_MM = 2.8
HOME_BACKOFF_X_MA = 1200       # force cap while backing off
HOME_BACKOFF_Y_MA = 1750
HOME_FEED_MM_MIN = 360.0       # first touch and back-off
HOME_SLOW_MM_MIN = 180.0       # second touch
HOME_TRAVEL_X_MM = 95.0        # give up if no wall within this distance
HOME_TRAVEL_Y_MM = 60.0
HOME_OFFSET_X_MM = 0.6         # calibrate
HOME_OFFSET_Y_MM = 0.1         # calibrate

# Motion. All are adjustable at runtime with M203/M204/M220.
DEFAULT_FEED_MM_MIN = 1500.0
RAPID_FEED_MM_MIN = 6000.0
MAX_FEED_MM_MIN = 12000.0
ACCEL_MM_S2 = 800.0
JUNCTION_DEVIATION_MM = 0.05
MOTOR_MAX_RPM = 90.0           # also clamped by each servo's Velocity Limit.
SLICE_MS = 30                  # one Sync Write of goal + velocity per slice.
VELOCITY_MARGIN = 1.15         # profile velocity headroom per slice.
QUEUE_SIZE = 32

# Pen: hobby PWM servo on a spare GPIO.
PEN_PWM_PIN = 28
PEN_PWM_FREQ = 50
PEN_UP_US = 1000
PEN_DOWN_US = 1400
PEN_DELAY_MS = 150
PEN_UP_BACK_US = 60            # lift this much too far, then come back (stops the hum); 0 = off
PEN_Z_THRESHOLD = 0.5          # Z <= threshold means pen down.

# On-board LCD (ST7789 240x135), TF card and buttons.
LCD_SPI_ID = 1
LCD_SCK_PIN = 10
LCD_MOSI_PIN = 11
LCD_DC_PIN = 8
LCD_CS_PIN = 9
LCD_RST_PIN = 12
LCD_BL_PIN = 25
LCD_X_OFFSET = 40
LCD_Y_OFFSET = 53

SD_SPI_ID = 0
SD_SCK_PIN = 18
SD_MOSI_PIN = 19
SD_MISO_PIN = 20
SD_CS_PIN = 23
SD_MOUNT = "/sd"

BUTTON_UP_PIN = 3
BUTTON_DOWN_PIN = 4
BUTTON_ENTER_PIN = 5
BUTTON_DEBOUNCE_MS = 20
CANCEL_HOLD_MS = 1000

USB_BAUDRATE = 115_200  # informational; USB CDC ignores it.
