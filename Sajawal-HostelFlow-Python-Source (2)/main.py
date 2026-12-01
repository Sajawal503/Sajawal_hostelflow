"""Entry point for Sajawal HostelFlow (Flet).

Desktop/web:  python main.py
Android APK:  flet build apk
"""
import flet as ft

from hostelflow.app import main

if __name__ == "__main__":
    ft.app(target=main)
