#!/usr/bin/env python3
import time
try:
    import RPi.GPIO as GPIO
except ImportError:
    print("RPi.GPIO not found. Please run this on a Raspberry Pi.")
    exit(1)

# LED GPIO Pins (BCM)
LED_RED = 17
LED_GREEN = 27

print("Starting LED Hardware Test...")
print("Wiring Check:")
print(f" - Red LED: GPIO {LED_RED} (Physical Pin 11)")
print(f" - Green LED: GPIO {LED_GREEN} (Physical Pin 13)")
print(" - GND: Any Ground Pin (e.g., Pin 6 or 9)")

try:
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(LED_RED, GPIO.OUT)
    GPIO.setup(LED_GREEN, GPIO.OUT)

    print("\nTesting Red LED...")
    GPIO.output(LED_RED, GPIO.HIGH)
    time.sleep(2)
    GPIO.output(LED_RED, GPIO.LOW)

    print("Testing Green LED...")
    GPIO.output(LED_GREEN, GPIO.HIGH)
    time.sleep(2)
    GPIO.output(LED_GREEN, GPIO.LOW)

    print("\nCycling both LEDs (Red -> Green -> Both)...")
    for _ in range(3):
        GPIO.output(LED_RED, GPIO.HIGH)
        time.sleep(0.5)
        GPIO.output(LED_RED, GPIO.LOW)
        GPIO.output(LED_GREEN, GPIO.HIGH)
        time.sleep(0.5)
        GPIO.output(LED_GREEN, GPIO.LOW)
    
    GPIO.output(LED_RED, GPIO.HIGH)
    GPIO.output(LED_GREEN, GPIO.HIGH)
    time.sleep(1)
    GPIO.output(LED_RED, GPIO.LOW)
    GPIO.output(LED_GREEN, GPIO.LOW)

    print("\nTest Complete! If the LEDs blinked correctly, your hardware is ready.")

finally:
    GPIO.cleanup()
