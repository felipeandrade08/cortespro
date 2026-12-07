"""Usado pelo iniciar.bat: imprime o caminho deste Python se ele servir pro CortesPro (64 bits, 3.10 a 3.13)."""
import struct
import sys

if struct.calcsize("P") == 8 and (3, 10) <= sys.version_info[:2] <= (3, 13):
    print(sys.executable)
