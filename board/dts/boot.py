#!/usr/bin/env python3
"""Mizar-Z7020 boot.py (safe no-op).

PYNQ-Z2's default boot.py auto-loads BaseOverlay('base.bit') and toggles Z2 LEDs.
On Mizar-Z7020, PL pinouts differ completely, so NO bitstream is auto-loaded at boot.
Overlays are loaded explicitly by user applications via pynq.Overlay().
"""
